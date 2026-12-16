<?php
// Readers' requests for an AI summary of a bill that has none (the button in templates/_ai.html,
// static/ai-request.js). Nothing is generated here: the owner approves each bill on Discord,
// where tools/discord/bot.py (on the VPS) reads this queue.
//
//   GET  ?a=challenge&druk=N            -> {challenge, bits}
//   POST ?a=request {druk, challenge, nonce, website}   -> {state, count}
//   GET  ?a=status&druk=N               -> {state, count}       (the button on a return visit)
//   GET  ?a=queue&key=K                 -> {druk: {state, count, first, last}}   (the bot)
//   POST ?a=state {key, druk, state}    -> {ok}                 (the bot)
//
// Against spam: only bills in the build's api/v1/ai-eligible.json; a proof of work (the challenge
// is sealed with the time, so it cannot be reused or made up); a hidden field bots fill in; one
// request per bill per address and at most PER_DAY a day. Addresses are kept only as keyed hashes
// with the day in them, deleted after KEEP_DAYS. Data next to speedrun.php's, outside the web folder.

declare(strict_types=1);

const BITS = 16;              // proof of work: leading zero bits of SHA-256 (about 65,000 tries)
const MIN_AGE = 1;            // seconds between challenge and request (scripts answer at once); timed in milliseconds
const MAX_AGE = 600;
const PER_DAY = 5;            // requests per address per day
const KEEP_DAYS = 3;
// The bot's key is on the VPS (/etc/sejmomat-discord.env, SEJMOMAT_AI_KEY); here only its SHA-256.
const BOT_KEY_SHA256 = 'cbb17d5e094dbf11a60d8b5aaccae577f64ae8cfb15b9d4dc8ec240716c0c865';
const STATES = ['new', 'sent', 'review', 'published', 'rejected', 'blocked'];

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');

function fail(int $code, string $message): void {
    http_response_code($code);
    echo json_encode(['error' => $message], JSON_UNESCAPED_UNICODE);
    exit;
}

function data_dir(): string {
    static $dir = null;
    if ($dir !== null) return $dir;
    foreach ([dirname(__DIR__, 2) . '/speedrun-data', __DIR__ . '/data'] as $candidate) {
        if ((is_dir($candidate) || @mkdir($candidate, 0700, true)) && is_writable($candidate)) {
            $dir = $candidate;
            break;
        }
    }
    if ($dir === null) fail(500, 'storage unavailable');
    if (str_starts_with($dir, __DIR__) && !file_exists("$dir/.htaccess")) {
        file_put_contents("$dir/.htaccess", "Require all denied\nDeny from all\n");
    }
    return $dir;
}

function secret(): string {
    $path = data_dir() . '/secret.key';   // shared with speedrun.php, which makes it the same way
    if (!file_exists($path)) {
        file_put_contents($path, bin2hex(random_bytes(32)), LOCK_EX);
        @chmod($path, 0600);
    }
    return hex2bin(trim((string)file_get_contents($path)));
}

function today(): string {
    return (new DateTime('now', new DateTimeZone('Europe/Warsaw')))->format('Y-m-d');
}

function locked_update(string $path, callable $change): mixed {
    $fh = fopen($path, 'c+');
    if (!$fh) fail(500, 'storage unavailable');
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

function body(): array {
    $json = json_decode((string)file_get_contents('php://input'), true);
    return is_array($json) ? $json : $_POST;
}

function now_ms(): int {
    return (int) floor(microtime(true) * 1000);
}

function druk(mixed $value): string {
    $druk = (string)$value;
    if (!preg_match('/^\d{1,6}$/', $druk)) fail(400, 'Nieprawidłowy numer druku.');
    return $druk;
}

function eligible(string $druk): bool {
    $list = json_decode((string)@file_get_contents(dirname(__DIR__) . '/api/v1/ai-eligible.json'), true);
    return is_array($list) && in_array($druk, $list, true);
}

function queue_path(): string { return data_dir() . '/ai-requests.json'; }

function public_view(array $q, string $druk): array {
    $r = $q[$druk] ?? null;
    return ['state' => $r['state'] ?? 'none', 'count' => $r['count'] ?? 0];
}

function bot_only(?string $key): void {
    if (!is_string($key) || !hash_equals(BOT_KEY_SHA256, hash('sha256', $key))) fail(403, 'forbidden');
}

$action = $_GET['a'] ?? '';

if ($action === 'challenge') {
    $druk = druk($_GET['druk'] ?? '');
    if (!eligible($druk)) fail(404, 'Ten druk nie przyjmuje próśb o streszczenie.');
    // the time in milliseconds: in whole seconds a request a moment later passed whenever a second began in between
    $payload = $druk . '.' . now_ms() . '.' . bin2hex(random_bytes(8));
    $challenge = $payload . '.' . substr(hash_hmac('sha256', 'ai|' . $payload, secret()), 0, 32);
    echo json_encode(['challenge' => $challenge, 'bits' => BITS]);
    exit;
}

if ($action === 'request') {
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') fail(405, 'POST only');
    $in = body();
    $druk = druk($in['druk'] ?? '');
    if (($in['website'] ?? '') !== '') fail(400, 'Nie udało się wysłać prośby.');   // the hidden field
    $parts = explode('.', (string)($in['challenge'] ?? ''));
    if (count($parts) !== 4) fail(400, 'Odśwież stronę i spróbuj jeszcze raz.');
    [$cDruk, $cTime, $cSalt, $cMac] = $parts;
    $expected = substr(hash_hmac('sha256', "ai|$cDruk.$cTime.$cSalt", secret()), 0, 32);
    // a challenge handed out before the change to milliseconds carries seconds (valid for MAX_AGE after a deploy)
    $issued = (int)$cTime < 100_000_000_000 ? (int)$cTime * 1000 : (int)$cTime;
    $age = now_ms() - $issued;   // milliseconds
    if (!hash_equals($expected, $cMac) || $cDruk !== $druk || $age < MIN_AGE * 1000 || $age > MAX_AGE * 1000) {
        fail(400, 'Odśwież stronę i spróbuj jeszcze raz.');
    }
    $nonce = (string)($in['nonce'] ?? '');
    if (!preg_match('/^\d{1,12}$/', $nonce)) fail(400, 'Odśwież stronę i spróbuj jeszcze raz.');
    $digest = hash('sha256', $in['challenge'] . ':' . $nonce, true);
    $zero = intdiv(BITS, 8);
    $solved = substr($digest, 0, $zero) === str_repeat("\0", $zero)
        && (BITS % 8 === 0 || (ord($digest[$zero]) >> (8 - BITS % 8)) === 0);
    if (!$solved) {
        fail(400, 'Odśwież stronę i spróbuj jeszcze raz.');
    }
    if (!eligible($druk)) fail(404, 'Ten druk nie przyjmuje próśb o streszczenie.');

    $day = today();
    $who = hash_hmac('sha256', ($_SERVER['REMOTE_ADDR'] ?? '') . '|' . $day, secret());
    $result = locked_update(queue_path(), function ($q) use ($druk, $who, $day, $in) {
        // forget addresses older than KEEP_DAYS, and challenges used (one request each)
        $cut = (new DateTime($day))->modify('-' . KEEP_DAYS . ' days')->format('Y-m-d');
        $meta = $q['_'] ?? ['rate' => [], 'used' => []];
        $meta['rate'] = array_filter($meta['rate'], fn($d) => $d === $day, ARRAY_FILTER_USE_KEY);
        $meta['used'] = array_filter($meta['used'], fn($t) => $t > time() - MAX_AGE);
        foreach ($q as $k => &$r) {
            if ($k !== '_') $r['who'] = array_filter($r['who'] ?? [], fn($d) => $d >= $cut);
        }
        unset($r);
        $used = substr(hash('sha256', (string)$in['challenge']), 0, 16);
        if (isset($meta['used'][$used])) { $q['_'] = $meta; return [$q, ['error' => 'Odśwież stronę i spróbuj jeszcze raz.']]; }
        $meta['used'][$used] = time();
        $r = $q[$druk] ?? ['state' => 'new', 'count' => 0, 'first' => time(), 'who' => []];
        if (in_array($r['state'], ['rejected', 'blocked'], true)) {
            $q['_'] = $meta;
            return [$q, ['state' => $r['state'], 'count' => $r['count']]];
        }
        if (isset($r['who'][$who])) { $q['_'] = $meta; return [$q, ['state' => $r['state'], 'count' => $r['count']]]; }
        $meta['rate'][$day][$who] = ($meta['rate'][$day][$who] ?? 0) + 1;
        if ($meta['rate'][$day][$who] > PER_DAY) { $q['_'] = $meta; return [$q, ['error' => 'Na dziś to już wszystkie prośby z tego urządzenia.', 'code' => 429]]; }
        $r['who'][$who] = $day;
        $r['count']++;
        $r['last'] = time();
        $q[$druk] = $r;
        $q['_'] = $meta;
        return [$q, ['state' => $r['state'], 'count' => $r['count']]];
    });
    if (isset($result['error'])) fail($result['code'] ?? 400, $result['error']);
    echo json_encode($result);
    exit;
}

if ($action === 'status') {
    $druk = druk($_GET['druk'] ?? '');
    $q = json_decode((string)@file_get_contents(queue_path()), true) ?: [];
    echo json_encode(public_view($q, $druk));
    exit;
}

if ($action === 'queue') {
    bot_only($_GET['key'] ?? null);
    $q = json_decode((string)@file_get_contents(queue_path()), true) ?: [];
    unset($q['_']);
    $out = [];
    foreach ($q as $druk => $r) {
        $out[$druk] = ['state' => $r['state'], 'count' => $r['count'], 'first' => $r['first'] ?? 0, 'last' => $r['last'] ?? 0];
    }
    echo json_encode($out);
    exit;
}

if ($action === 'state') {
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') fail(405, 'POST only');
    $in = body();
    bot_only($in['key'] ?? null);
    $druk = druk($in['druk'] ?? '');
    $state = (string)($in['state'] ?? '');
    if (!in_array($state, STATES, true)) fail(400, 'bad state');
    locked_update(queue_path(), function ($q) use ($druk, $state) {
        $q[$druk] = ($q[$druk] ?? ['count' => 0, 'first' => time(), 'who' => []]);
        $q[$druk]['state'] = $state;
        return [$q, null];
    });
    echo json_encode(['ok' => true]);
    exit;
}

fail(400, 'unknown action');
