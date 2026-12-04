#!/bin/sh
# Installs the Discord bot on the stream's VPS (run as root, from a checkout of the repo):
#   sudo sh tools/discord/setup-vps.sh [code dir]     (default: this checkout)
# - discord.py in /opt/sejmomat/.venv
# - Claude Code for the sejmomat user (log in once afterwards: see the end of this script)
# - a deploy key for pushing approved summaries (printed; add it on GitHub with write access)
# - the sejmomat-discord service
# Needs /etc/sejmomat-discord.env with DISCORD_TOKEN and SEJMOMAT_AI_KEY.
set -eu
CODE_DIR=$(cd "${1:-$(dirname "$0")/../..}" && pwd)
ENV=/etc/sejmomat-discord.env
HOME_DIR=/var/lib/sejmomat
as_bot() { sudo -u sejmomat -H env HOME="$HOME_DIR" bash -c "$1"; }

[ -f "$ENV" ] || { echo "missing $ENV"; exit 1; }
echo "== discord.py"
as_bot "/opt/sejmomat/.venv/bin/pip install --quiet --progress-bar on 'discord.py>=2.4'"

echo "== Claude Code"
if [ ! -x "$HOME_DIR/.local/bin/claude" ]; then
  as_bot "curl -fsSL https://claude.ai/install.sh | bash"
fi

echo "== deploy key"
if [ ! -f "$HOME_DIR/.ssh/sejmomat_deploy" ]; then
  as_bot "mkdir -p ~/.ssh && chmod 700 ~/.ssh && ssh-keygen -q -t ed25519 -N '' -C sejmomat-vps-discord -f ~/.ssh/sejmomat_deploy"
fi
as_bot "git -C /opt/sejmomat remote set-url --push origin git@github.com:TheBeardedPole/sejmomat.git"
grep -q '^SEJMOMAT_GIT_SSH=' "$ENV" || echo "SEJMOMAT_GIT_SSH=$HOME_DIR/.ssh/sejmomat_deploy" >> "$ENV"
grep -q '^CLAUDE_BIN=' "$ENV" || echo "CLAUDE_BIN=$HOME_DIR/.local/bin/claude" >> "$ENV"

echo "== service"
sed "s#CODE_DIR#$CODE_DIR#" "$CODE_DIR/tools/vps/sejmomat-discord.service" > /etc/systemd/system/sejmomat-discord.service
systemctl daemon-reload
systemctl enable --now sejmomat-discord
systemctl restart sejmomat-discord

echo
echo "Deploy key (GitHub: repo Settings > Deploy keys, allow write access):"
cat "$HOME_DIR/.ssh/sejmomat_deploy.pub"
echo
echo "Log Claude Code in once (opens a link to sign in):"
echo "  sudo -u sejmomat -H env HOME=$HOME_DIR $HOME_DIR/.local/bin/claude"
echo "Logs: journalctl -u sejmomat-discord -f"
