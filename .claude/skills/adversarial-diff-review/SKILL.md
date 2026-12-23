---
name: adversarial-diff-review
description: Multi-agent adversarial review of a change to this xmonad/xmobar setup: parallel lens reviewers (correctness, tool contract, CLAUDE.md rules, system and security, session and install, cost, tests), each finding then sent to an independent verifier told to refute it. Use before committing or pushing a sizeable change (xmonad.hs, a new xm-* script, anything under config/system/ or install.sh), or after a review-fix batch, when a single-pass review would miss bugs or drown you in false positives. Invoke with "light" for a three-lens run (correctness, tool contract, rules) on small diffs or re-reviews.
---

# Adversarial diff review (lenses + per-finding refutation)

Adapted from the sandcastle project's skill of the same name, itself adapted from
Mikhail Drozdetskiy's `claude-skills` library (no licence: local use only). Two
phases: **Review**, one subagent per lens, in parallel; **Verify**, one refuter
per finding, in parallel. Only what survives verification gets fixed.

Reviewers and verifiers run as the project agents `diff-reviewer` and
`finding-refuter` (`.claude/agents/`). In a session started before those files
existed, use `general-purpose` and paste the agent file's body at the top of the
prompt: the prompts below are self-sufficient either way.

## Modes

- **full** (default): every lens below. For xmonad.hs changes beyond a key
  binding, new background scripts, and anything touching config/system/,
  sudoers, install.sh, the lock, dim or the login/session path.
- **light** (`/adversarial-diff-review light`): `correctness`, `tool-contract`,
  `rules` only. For small diffs (≲300 lines) and re-reviews after a fix pass. Do
  NOT go light when the diff touches config/system/, sudo, install.sh, xm-lock,
  xm-dim or xm-session.
- The checklist lenses (`rules`, `system`, `session`, `cost`, `tests`) may run
  one tier down (`sonnet`). The judgment lenses (`correctness`, `tool-contract`)
  and ALL refuters stay on the session's model: a refuter's verdict is final, so
  it never runs below the finder it judges.

## Where to start: the last stamp

Every finished review leaves a stamp: an annotated tag `review/YYYY-MM-DD` on
the commit its fixes left behind, and a record in `.claude/reviews/` (what was
reviewed, every finding and verdict, what only hardware can confirm). Unless
the user names another range, review everything since the latest stamp:

```
last=$(git tag --list 'review/*' --sort=-creatordate | head -1)
git log --oneline "$last"..HEAD; git diff "$last"   # commits since, plus the working tree
```

Read that review's record first: its refuted findings are settled (put them
under "decisions" in COMMON) and its confirmed ones were fixed, so a reviewer
finding one again means the fix didn't hold. No stamp yet: the whole code, as
the first review (`2026-12-24`) did.

## Step 0: fill the shared preamble

Everything every agent must know goes into one `COMMON` block, reused verbatim in
every reviewer AND refuter prompt:

```
Repo: /home/l/dev/.config (xmonad/ = xmonad.hs, xmobar/, bin/xm-*; config/ =
other programs' settings; config/system/ = installed with sudo; tests/; hooks/).
Diff: <`git diff review/<last>` (everything since the last stamp, the working
tree included) + untracked files from `git status --short` | `git diff A..B`
when the user names a range>; files: <list>.
Read full files where needed. Run `git status` first.
The change does: <one or two lines in the user's words>.
Decisions already taken, do NOT report them as bugs: CLAUDE.md (Keys, Behaviour
rules, Layout), the README sections the change touches, <commit messages or
choices made in this session; list explicitly rejected options verbatim>.
Installed versions, never from memory: xmonad 0.18.0 / xmonad-contrib 0.18.1
sources under /usr/share/doc/libghc-xmonad{,-contrib}-doc/html/src/; other
programs: man, --help, --version.
Never run xm-* scripts, xdotool, notify-send or install.sh for real: only
`tests/run <file> -k <name>` (Xvfb, stubs), never --live.
`python3 -m unittest discover -s tests` is <green | failing: which>; no style
nits. Report only findings grounded in specific lines. No personal data
(Wi-Fi names, MACs, serials, tokens) in findings: cite file:line.
```

## Step 1: Review (one agent per lens, all in ONE message so they run in parallel)

| Lens | Prompt = COMMON + |
|---|---|
| `correctness` | LENS: correctness/concurrency. <the riskiest new mechanisms, e.g.: two presses or two xm-* instances at once and their flock locks; background loops and what kills them; traps and cleanup on every exit path; `set -euo pipefail` surprises (a grep finding nothing, a subshell's exit code); X event order and properties read before they're set; ExtensibleState, manageHook/handleEventHook order, closingSlot and the frost marks in xmonad.hs> |
| `tool-contract` | LENS: tool contract. Check every xmonad / xmonad-contrib call in the diff against the INSTALLED sources (argument order, what a hook combinator really composes, defaults), and every external program call (xmobar markup and commands, notify-send / dunstify hints, picom options and rules, xdotool, xprop, nmcli, pactl, playerctl, brightnessctl, i3lock, xss-lock, xrandr, trayer, feh) against its installed man page or --help: flags that exist in this version, output formats parsed, exit codes relied on |
| `rules` | LENS: CLAUDE.md rules. Go through EVERY rule in CLAUDE.md the change could touch and give kept / broken / n/a with file:line: Alt vs Super scheme and no Mod+Shift for programs; collisions with existing keys (Claude's Ctrl+Shift+/ included); removed keys staying removed; each new key's description and pairing, KEYCAPS, README picture redrawn; a dunst pop-up for every user-visible state change; no dim or lock during video; open/close with frost and puff (or fade for glass windows and splash), nothing on a workspace switch or behind fullscreen; no confirmation dialogs; no workspace rules, _NET_WM_DESKTOP ignored; bar fields fixed width; new files in the right folder |
| `system` | LENS: system and security. Files under config/system/ and what install.sh does with sudo: sudoers entries (exact command, no wildcards or arguments a user can steer), the root helper's input handling, udev rules, file owners and modes; shell or markup injection from strings the user doesn't control (window titles, SSIDs, Bluetooth names, track titles, file names) into bash, xmobar `<action>`/`<fc>`, pango in dunst; temp files with fixed names; nothing personal or secret committed |
| `session` | LENS: session and install. Does xmonad.hs still compile (a broken build is a black screen at login); what happens on Alt+Q restart (spawns doubled, watchers left running, state lost) and at login (autostart order, xm-splash waiting for it); does install.sh copy every new or renamed file, remove dropped ones, back up instead of clobbering, stay idempotent, keep `--no-apt` free of sudo; a package a new script needs listed in install.sh's packages |
| `cost` | LENS: cost. Polling loops vs waiting for events, how often each bar field runs and forks, the bar scripts' 5% budget and the background watchers' 1%, nothing waking the NVIDIA card (no nvidia-smi or /dev/nvidia* while it sleeps), work done per key repeat, files written on every tick (SSD), bar fields keeping their width in every state |
| `tests` | LENS: tests. Does a test exercise what the change does (would it fail with the change reverted?); can any new test reach the real desktop (a program not stubbed, DISPLAY not the Xvfb one, writes to the real ~/.config); timing assumptions that break under load (tests/run runs classes side by side; QUIET is for timing checks); README's test table updated |

Each reviewer returns findings as: title, file:line, severity, mechanism + evidence.
Rules items "broken" become findings (major, or critical for a black screen /
lock / dim rule).

## Step 2: Verify (one refuter per finding, all in ONE message)

Prompt = COMMON +
```
A reviewer (lens: <lens>) reported this finding. Adversarially VERIFY it: try to
refute it by reading the actual code (and the installed sources or man pages when
the claim is about a program's behaviour; an Xvfb test run if that settles it).
Default to NOT real if the code already handles it, if it contradicts a decision
above, or if it is speculative without a concrete failure path. A real mechanism
only the laptop's hardware can trigger is REAL, marked "needs hardware".
Answer: REAL or NOT REAL, corrected severity, and the file:line that decides it.
FINDING: <title> [<severity>] in <file:line>
<description>
```

## Step 3: Report and fix

1. **Dedupe** confirmed findings: one root cause through several lenses is one fix.
2. Report to the user: confirmed (with severity and file:line), then refuted with
   the one-line reason, then what only real hardware can confirm. Refuted findings
   are evidence of review depth, not noise.
3. Fix only on the user's go-ahead. Then `python3 -m unittest discover -s tests`
   green, `./install.sh --no-apt` if the user wants it deployed, and leave it
   uncommitted unless asked (CLAUDE.md Workflow).
4. **Stamp** (when the user asks to commit the fixes): write
   `.claude/reviews/YYYY-MM-DD.md` like the last one (reviewed range, how it
   ran, confirmed with severity and where, refuted with the reason, hardware
   only); bump `VERSION` (fixes only: last number; new keys or features:
   middle) with a `CHANGELOG.md` entry; commit; then tag that commit
   `git tag -a review/YYYY-MM-DD` and `git tag -a vX.Y.Z`, each with a
   one-line message saying the counts. Don't push unless asked.

## With the Workflow tool (dynamic workflows)

When the session has the `Workflow` tool, run the same lenses as a script so the
phases and per-agent progress show in the workflow view. Shape:

```js
export const meta = { name: 'adversarial-review', description: 'Lens review + refutation',
  phases: [{ title: 'Review' }, { title: 'Verify' }] }
const COMMON = `<the Step 0 block>`
const LENSES = [ /* { key, prompt, model? } from the Step 1 table */ ]
const MODE = '<full|light>'
const ACTIVE = MODE === 'light'
  ? LENSES.filter(l => ['correctness', 'tool-contract', 'rules'].includes(l.key))
  : LENSES
const results = await pipeline(ACTIVE,
  l => agent(`${COMMON}\n${l.prompt}`, { label: `review:${l.key}`, phase: 'Review',
    schema: FINDINGS_SCHEMA, model: l.model, agentType: 'diff-reviewer' }),
  (review, lens) => parallel((review?.findings ?? []).map(f => () =>
    agent(`${COMMON}\n<the Step 2 prompt for f, lens.key>`,
      { label: `verify:${f.title.slice(0, 40)}`, phase: 'Verify',
        schema: VERDICT_SCHEMA, agentType: 'finding-refuter' })   // no model override
      .then(v => ({ ...f, lens: lens.key, verdict: v })))))
const all = results.filter(Boolean).flat().filter(Boolean)
return { confirmed: all.filter(f => f.verdict?.isReal),
         refuted: all.filter(f => !f.verdict?.isReal).map(f => ({ title: f.title, why: f.verdict?.reasoning })) }
```

`FINDINGS_SCHEMA`: `{ findings: [{ title, file, severity: critical|major|minor,
description }] }`. `VERDICT_SCHEMA`: `{ isReal: boolean, needsHardware: boolean,
reasoning: string }`.

## Pitfalls

- **No decisions in COMMON ⇒ noise.** Reviewers "find" everything chosen on
  purpose (removed keys, no confirmation dialogs, light over feature-rich). Cite
  CLAUDE.md and list rejected options verbatim.
- **Committed-range blindness.** Here the change is usually uncommitted: give the
  working-tree diff and the untracked files, not `HEAD~1..HEAD`.
- **A reviewer on the real screen.** Running an xm-* script "to check" pops up
  dunst, moves windows or locks the screen: the agents are told not to; keep the
  prompts saying so.
- **Don't skip Verify to save tokens.** Acting on raw findings wastes hours on
  non-bugs.
- **Reviewer severity is a prior, not a verdict**: let the refuter recalibrate.
- **Point lenses at the specific new mechanisms** ("xm-dim's video check: what it
  reads from playerctl and when"), not "find bugs". Specific pointers double the
  hit rate.
