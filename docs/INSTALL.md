# Install and use on your own computer

This takes about 10 minutes. Nothing here costs money, needs an API key, or uses `pip install`.

## What you need

| | |
|---|---|
| **Claude Code** | the Claude desktop app (Code tab), the `claude` CLI, or the VS Code / JetBrains extension; see [claude.com/claude-code](https://claude.com/claude-code) |
| **Python 3.9+** | Windows: [python.org](https://www.python.org/downloads/) (tick "Add to PATH"; `py -3 --version` should work). macOS / Linux: `python3 --version` |
| **Git** | optional: lets you `git clone` and update. Otherwise use GitHub's **Code → Download ZIP** |
| **StockGPT account** | only for placing paper orders (`india-broker`). Everything else works without one |

## Step 1: Download

```powershell
git clone https://github.com/jugalshahh/nse-day-trader-skills.git
```

Or download the ZIP from GitHub and unzip it.

## Step 2: Copy the skills to where Claude finds them

Claude Code loads personal skills from `~/.claude/skills/`: one folder per skill, each with a `SKILL.md`.

**Windows (PowerShell):**

```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse -Force nse-day-trader-skills\skills\india-* "$HOME\.claude\skills\"
```

**macOS / Linux:**

```bash
mkdir -p ~/.claude/skills
cp -r nse-day-trader-skills/skills/india-* ~/.claude/skills/
```

You should now have `~/.claude/skills/india-scanner/SKILL.md`, and the same for the other ten skills plus `india-common`.

> **Just for one project?** Copy them into that project's `.claude/skills/` folder instead. They then load only when Claude Code is opened in that folder.

## Step 3: Make a project folder and open Claude Code in it

The skills keep your settings, watchlist and plans in a `trader-in/` folder inside whichever folder you open Claude Code in, so use one folder for trading:

```powershell
mkdir my-trading
cd my-trading
claude
```

In the desktop app, open the folder in the Code tab instead.

If Claude Code was already open, start a new session so it picks up the new skills. Type `/india` and the eleven skills should appear in the menu.

## Step 4: Check it works

Ask Claude, or type:

```
/india-alerts clock
```

It should print NSE's status (open, closed or holiday) in IST. Then build the stock list and run your first scan:

```
/india-scanner universe
/india-scanner daily --index nifty50
```

The first creates `trader-in/universe.txt` (about 2,400 NSE stocks); the second lists Nifty 50 setups.

Claude asks your permission before running each script the first time. That is normal.

**Or run the scripts directly, without Claude:**

```powershell
py -3 "$HOME\.claude\skills\india-scanner\scan.py" daily --index nifty50
```

On macOS / Linux: `python3 ~/.claude/skills/india-scanner/scan.py daily --index nifty50`.

## Step 5: Set your rules

```
/india-budget set my rules
```

Claude asks about your budget, your maximum loss per trade and per day, and similar limits, then writes `trader-in/config.json`.
Or copy [`skills/india-budget/config.example.json`](../skills/india-budget/config.example.json) to `trader-in/config.json` and edit it. Every key is explained in [SETUP.md](SETUP.md#2-your-rules-in-rupees-trader-inconfigjson).

## Step 6 (optional): Connect the StockGPT paper broker

You only need this to place paper orders through `/india-broker`. Full steps are in [SETUP.md §3](SETUP.md#3-connect-the-stockgpt-paper-broker-india-broker).

1. Sign up at [stock-gpt-six.vercel.app](https://stock-gpt-six.vercel.app/).
2. In your **own terminal**, never in a chat with Claude:
   ```powershell
   setx STOCKGPT_USERNAME "your-username"
   setx STOCKGPT_PASSWORD "your-password"
   ```
   On macOS / Linux, add `export STOCKGPT_USERNAME=...` and `export STOCKGPT_PASSWORD=...` to `~/.zshrc` or `~/.bashrc`.
3. Create `.mcp.json` in your trading folder. Copy it from [`stockgpt_mcp.example.json`](../skills/india-broker/stockgpt_mcp.example.json) and change the two paths to your own: the skill's `stockgpt_mcp.py` and your folder's `trader-in`. On macOS / Linux, use `"command": "python3"` and `"args": ["/Users/you/.claude/skills/india-broker/stockgpt_mcp.py"]`.
4. Restart Claude Code and approve the `stockgpt` server when it asks. Keep the order tools on **"Needs approval"**; never "Always allow".

## A trading day

| When (IST) | Run | What you get |
|---|---|---|
| Before 9:15 | `/india-scanner daily --index nifty200` | the watchlist |
| | `/india-news` | news and NSE filings on the watchlist |
| After 9:35 | `/india-scanner orb --index nifty50` | opening-range breakouts |
| | `/india-entry check SYMBOL` | did it trigger? |
| | `/india-exit plan --write` | stop, target and tick |
| | `/india-timemachine` | the odds, honestly |
| | `/india-budget --write` | how many shares, including charges |
| | `/india-risk` | PASS or BLOCK |
| | `/india-broker` | the order ticket; nothing is sent until you say yes **and** click Allow once |
| While in a trade | `/india-alerts add --from-plan` | stop, target and flat-by-15:10 alerts |
| Any time | `/india-analyst TCS`, `/india-insider list --promoters` | results, insider trades |

You can also just talk to it: "scan the Nifty 50 for breakouts", "how were Infosys's results", "what are the odds on this trade", "is this order safe".

## Updating

```powershell
cd nse-day-trader-skills
git pull
Copy-Item -Recurse -Force skills\india-* "$HOME\.claude\skills\"
```

Your `trader-in/` folder (config, watchlist, history) is not touched.

## Uninstalling

Delete the `india-*` folders from `~/.claude/skills/`. Delete `trader-in/` too if you no longer want your settings and history.

## Troubleshooting

| Problem | Fix |
|---|---|
| `/india-...` doesn't show up | Check that `~/.claude/skills/india-scanner/SKILL.md` exists (not nested one folder deeper), then start a new Claude Code session |
| `py` is not recognized (Windows) | Reinstall Python from python.org with the "py launcher" option, or ask Claude to use `python` |
| `CERTIFICATE_VERIFY_FAILED` | That Python can't verify HTTPS, which is common with MSYS2/Git-Bash Pythons. Use the python.org Python (`py -3`). On macOS, run "Install Certificates.command" in the Python folder |
| `no budget: pass --budget or set "budget"` | Do Step 5 |
| Some charts fail or show no data | Yahoo is free and sometimes slow or patchy; run it again. NSE's archive files are only there on trading days |
| `stockgpt` tools missing | Check `.mcp.json` paths, restart Claude Code, and make sure the variables from Step 6 are set in a **new** terminal |
| StockGPT is slow on the first call | The free server is waking up; it answers within about a minute |

Paper trading only by default. Not financial advice.
