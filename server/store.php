<?php
// Readers' data (league accounts, sessions, emails, Kompas answers, the AI request queue, the speedrun boards):
// in the hosting's MySQL when the config has a database (db_name, or db_dsn), else in JSON files as before.
// Shared by fantasy.php, ai-request.php and speedrun.php; copied with them to /srv/ (a request for it gets 404).
//
// A "collection" is what used to be one JSON file: an array whose entries (a user, a session, a queued bill…) are
// kept one per row, so an update writes only the entries it changed. Entries come back in the order they were first
// added, as PHP keeps them. store_update() holds a lock on the collection while it reads, changes and writes, as the
// file's flock did; the change is one transaction.
//
// Moving over: the first time a collection is used with a database, its JSON file (if any) is imported under the
// lock, read back and compared, and only then deleted (it holds personal data, and deleting an account must delete
// it everywhere). A collection is marked as moved in sm_moved, so an empty collection is never re-imported.

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === realpath(__FILE__)) {
    http_response_code(404);
    exit;
}

function store_config(): array {
    static $c = null;
    if ($c !== null) return $c;
    $c = [];
    foreach ([dirname(__DIR__, 2) . '/fantasy-data/config.php', __DIR__ . '/data/fantasy/config.php'] as $path) {
        if (file_exists($path)) { $c = (array)(require $path); break; }
    }
    return $c;
}

function store_fail(): never {
    if (function_exists('fail')) fail(500, 'storage unavailable');
    http_response_code(500);
    exit;
}

function store_db(): ?PDO {
    static $db = false;
    if ($db !== false) return $db;
    $c = store_config();
    $dsn = $c['db_dsn'] ?? (isset($c['db_name'])
        ? 'mysql:host=' . ($c['db_host'] ?? 'localhost') . ';dbname=' . $c['db_name'] . ';charset=utf8mb4' : null);
    if ($dsn === null) return $db = null;
    try {
        $db = new PDO($dsn, $c['db_user'] ?? null, $c['db_pass'] ?? null, [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_NUM,
        ]);
        $mysql = $db->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql';
        $opts = $mysql ? ' ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin' : '';
        $db->exec('CREATE TABLE IF NOT EXISTS sm_records (coll VARCHAR(64) NOT NULL, k VARCHAR(191) NOT NULL,'
                . ' seq BIGINT NOT NULL, v MEDIUMTEXT NOT NULL, PRIMARY KEY (coll, k))' . $opts);
        $db->exec('CREATE TABLE IF NOT EXISTS sm_moved (coll VARCHAR(64) NOT NULL PRIMARY KEY, at BIGINT NOT NULL,'
                . ' entries INT NOT NULL)' . $opts);
    } catch (PDOException $e) {
        error_log('store: ' . $e->getMessage());
        store_fail();
    }
    return $db;
}

function store_mysql(PDO $db): bool { return $db->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql'; }

function store_file_read(string $file): array {
    return file_exists($file) ? (json_decode((string)file_get_contents($file), true) ?: []) : [];
}

function store_rows(PDO $db, string $coll): array {
    $q = $db->prepare('SELECT k, v, seq FROM sm_records WHERE coll = ? ORDER BY seq');
    $q->execute([$coll]);
    $out = [];
    $seqs = [];
    foreach ($q->fetchAll() as [$k, $v, $seq]) {
        $out[$k] = json_decode($v, true);
        $seqs[(string)$k] = (int)$seq;
    }
    return [$out, $seqs];
}

function store_moved(PDO $db, string $coll): bool {
    $q = $db->prepare('SELECT 1 FROM sm_moved WHERE coll = ?');
    $q->execute([$coll]);
    return (bool)$q->fetchColumn();
}

// Writes what changed between $old (with its rows' seq) and $new.
function store_write(PDO $db, string $coll, array $old, array $seqs, array $new): void {
    $next = $seqs ? max($seqs) + 1 : 1;
    $del = $db->prepare('DELETE FROM sm_records WHERE coll = ? AND k = ?');
    $set = $db->prepare('UPDATE sm_records SET v = ? WHERE coll = ? AND k = ?');
    $add = $db->prepare('INSERT INTO sm_records (coll, k, seq, v) VALUES (?, ?, ?, ?)');
    foreach ($old as $k => $_) {
        if (!array_key_exists($k, $new)) $del->execute([$coll, (string)$k]);
    }
    foreach ($new as $k => $v) {
        $json = json_encode($v, JSON_UNESCAPED_UNICODE);
        if (!array_key_exists($k, $old)) $add->execute([$coll, (string)$k, $next++, $json]);
        elseif ($json !== json_encode($old[$k], JSON_UNESCAPED_UNICODE)) $set->execute([$json, $coll, (string)$k]);
    }
}

// Under the collection's lock: imports the JSON file once, checks it, deletes it.
function store_move(PDO $db, string $coll, string $file): void {
    if (store_moved($db, $coll)) return;
    $data = store_file_read($file);
    store_write($db, $coll, [], [], $data);
    [$back] = store_rows($db, $coll);
    if (json_encode($back) !== json_encode($data)) {
        throw new RuntimeException("store: $coll read back differently from $file");
    }
    $db->prepare('INSERT INTO sm_moved (coll, at, entries) VALUES (?, ?, ?)')->execute([$coll, time(), count($data)]);
}

function store_read(string $coll, string $file): array {
    $db = store_db();
    if ($db === null) return store_file_read($file);
    try {
        if (!store_moved($db, $coll)) return store_file_read($file);   // not moved yet: the file is still the data
        return store_rows($db, $coll)[0];
    } catch (PDOException $e) {
        error_log('store: ' . $e->getMessage());
        store_fail();
    }
}

function store_update(string $coll, string $file, callable $change): mixed {
    $db = store_db();
    if ($db === null) return store_file_update($file, $change);
    $mysql = store_mysql($db);
    $lock = "sejmomat:$coll";
    $moved = false;
    try {
        if ($mysql) {
            $got = $db->prepare('SELECT GET_LOCK(?, 20)');
            $got->execute([$lock]);
            if ((int)$got->fetchColumn() !== 1) store_fail();
            $db->beginTransaction();
        } else {
            $db->exec('BEGIN IMMEDIATE');   // SQLite (tests): one writer at a time
        }
        if (!store_moved($db, $coll)) { store_move($db, $coll, $file); $moved = file_exists($file); }
        [$old, $seqs] = store_rows($db, $coll);
        [$new, $result] = $change($old);
        store_write($db, $coll, $old, $seqs, $new);
        $mysql ? $db->commit() : $db->exec('COMMIT');
    } catch (Throwable $e) {
        try { $mysql ? ($db->inTransaction() && $db->rollBack()) : $db->exec('ROLLBACK'); } catch (Throwable) {}
        if ($mysql) { try { $db->prepare('SELECT RELEASE_LOCK(?)')->execute([$lock]); } catch (Throwable) {} }
        if ($e instanceof PDOException || $e instanceof RuntimeException) {
            error_log('store: ' . $e->getMessage());
            store_fail();
        }
        throw $e;
    }
    if ($mysql) $db->prepare('SELECT RELEASE_LOCK(?)')->execute([$lock]);
    if ($moved) @unlink($file);   // only once the import is committed
    return $result;
}

function store_file_update(string $file, callable $change): mixed {
    $fh = fopen($file, 'c+');
    if (!$fh) store_fail();
    flock($fh, LOCK_EX);
    $data = json_decode((string)stream_get_contents($fh), true) ?: [];
    [$data, $result] = $change($data);
    ftruncate($fh, 0);
    rewind($fh);
    fwrite($fh, json_encode($data, JSON_UNESCAPED_UNICODE));
    fflush($fh);
    flock($fh, LOCK_UN);
    fclose($fh);
    return $result;
}
