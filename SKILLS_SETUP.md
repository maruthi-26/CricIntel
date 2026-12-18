# CricIntel · Codex skills

Verified 16 December 2026 IST on the Windows desktop. The two skills are available to this Windows user across projects. CricIntel itself can run without Codex or either skill.

## Scope and verification

- Codex Desktop 26.1212.4238.0, bundled CLI 0.178.0-alpha.5, Windows build 26200, x64. PowerShell and the profile environment both resolved the home directory to `C:\Users\marut`. The project is a local OneDrive folder. The skill folders are ordinary directories under the user's profile, outside this project and outside the temporary execution directory. This check does not establish account-wide or other-device synchronization.
- [Codex local discovery](https://learn.chatgpt.com/docs/build-skills) specifies `$HOME\.agents\skills` for this user. No location override was found. `C:\Users\marut\.codex\skills` contained the bundled `.system` directory. Its `skill-installer` instructions and Python helper were inspected. The helper accepts `--dest` but copies just a selected subtree. The upstream manual copy option was used here to include the repository-level license and notice from the exact archive reviewed.
- A fresh local [Codex app-server](https://learn.chatgpt.com/docs/app-server) received only `initialize`, `initialized` and `skills/list` with `forceReload=true` and two directories. Both `C:\Users\marut\OneDrive\Desktop\CricIntel` and the initially empty `C:\Users\marut\AppData\Local\Temp\cricintel-discovery-bfe3aal8` returned 1,872 skills, zero discovery errors, and exactly one enabled entry at scope `user` for each of the two names below. The temporary test folder was automatically released. No model turn, extra skill root or configuration write was requested. Reload Codex if an older session does not yet show the new entry when you type `$`.
- Initial sandbox DNS lookup and the first sandboxed app-server state database open failed. Approved, narrowly scoped requests for source access and local discovery succeeded. No administrator installation, user configuration edits, model changes, hooks, hook approvals or npm global installations were made.

## Impeccable · installed and verified

- [Paul Bakaus / Impeccable](https://github.com/pbakaus/impeccable/tree/a298c522abcf1b4640b05982050d46b808d155df), [skill-v4.13.18](https://github.com/pbakaus/impeccable/releases/tag/skill-v4.13.18), a tagged beta. SHA `a298c522abcf1b4640b05982050d46b808d155df`. This pin follows the skill release stream. The browser extension has separate versions. [Usage guide](https://impeccable.style/docs/).
- Installed `C:\Users\marut\.agents\skills\impeccable` from the release's `.agents/skills/impeccable` build. Verified the downloaded ZIP SHA-256 `3c4698f4594b80b7eb8bf16ed23523ed32138cfb9cf49d1fbe6773e52ba520db` before copying. The target did not exist. All 68 files plus the Apache-2.0 LICENSE and third-party NOTICE.md were compared byte for byte with the archive. The build has 49 Markdown references, agent metadata, launchers, data and browser helpers. The relative Markdown links resolved.
- Reviewed the skill entry, guidance, platform mapping, installation and hook options, package manifest, launcher download and integrity checks, telemetry controls and browser helper network use. The npm wrapper lists Node 18.19+ and optional platform-specific engine packages. This manual setup uses no npm wrapper. Browser overlay, extension, account, live editing and automatic hook features were left unused. This was a targeted review, not a full audit or a reproducible build of the native binary.
- Downloaded the [official Windows x64 engine 0.1.53](https://github.com/pbakaus/impeccable/releases/tag/engine-v0.1.53) to `C:\Users\marut\.impeccable\bin\0.1.53\impeccable.exe` only after matching SHA-256 `0b6f412eaea63602ffa8687c5551ef50eb668e34f2dbf584aa25aa70a612394a` to the reviewed release manifest. The cache is user-scoped. The environment settings below apply to that shell only. Offline mode disables network features, including the separate update check.
- Invoke `$impeccable audit the auction room` or `$impeccable polish the player comparison table` in Codex. The offline context command resolved CricIntel and reported that product context was still to be written at initial setup. It also confirmed hooks were absent. Manual checks are intentional. The operating guidance favors familiar controls, consistent typography, distinct interaction states and a scan-friendly layout.

```powershell
$env:IMPECCABLE_OFFLINE = '1'
$env:DO_NOT_TRACK = '1'
$env:IMPECCABLE_BIN = Join-Path $HOME '.impeccable\bin\0.1.53\impeccable.exe'
if ((Get-FileHash -LiteralPath $env:IMPECCABLE_BIN).Hash -ne '0b6f412eaea63602ffa8687c5551ef50eb668e34f2dbf584aa25aa70a612394a') { throw 'Unexpected engine digest' }
$launcher = Join-Path $HOME '.agents\skills\impeccable\scripts\impeccable.cmd'
& $launcher context
& $launcher detect --json src
```

Use explicit project paths here because Git resolves the enclosing profile as its working tree.

## UI/UX Pro Max · reused and verified

- Existing path `C:\Users\marut\.agents\skills\ui-ux-pro-max`. Its metadata identifies a community copy dated 2026-02-27. The local skill lock does not attest a commit for this entry. The local version is pinned here by the inspected 27-file content digest `c54044d4c6b79b3fe61aa304137bfe4b4ecb859884d42c45140b1edac75b6c61`. To reproduce it, sort files by Windows path and SHA-256 the concatenation of each relative UTF-8 path with forward slashes, a NUL byte and the file's raw SHA-256 digest. The `SKILL.md` digest alone is `1fac53df3136de9ffc7f30689e3c754a5cd3e9a58659b44db37c032aa6ea2fe3`.
- [Next Level Builder upstream v2.15.0](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/tree/a38d04c3d5c298c851dbe5e6ee1965ee3de42cb5), SHA `a38d04c3d5c298c851dbe5e6ee1965ee3de42cb5`, MIT. This is the reference reviewed for installation and licensing. The pre-existing copy cannot be attributed to that release and has no separate local license file. It was left intact. No third-party skill payloads are redistributed with CricIntel.
- Reviewed upstream installation documentation, CLI manifest, global path handling and templates. The CLI lists chalk, commander, ora and prompts. Upstream reserves software installation for humans. If ever needed on a clean machine with the reviewed upstream CLI, the documented user command is `uipro init --ai universal --global`. Do not run this on top of the existing copy. The Python prerequisite is already met. All three installed scripts were inspected and need only the standard library. All 23 configured CSV files resolved and contained data.
- Invoke `$ui-ux-pro-max review this responsive dashboard` or run these tested searches using Python 3.13.5. The design-system query returned a data-dense dashboard, row feedback and filters. The chart search favored lines for trends and tabular alternatives for comparisons. The keyboard search highlighted tab order and skip links. The React results emphasized stable player IDs and controlled inputs. Generic marketing recommendations were excluded from the analyst workflow.

```powershell
$search = Join-Path $HOME '.agents\skills\ui-ux-pro-max\scripts\search.py'
python -B -X utf8 $search 'analytics dashboard cricket sports scouting light editorial' --design-system -p CricIntel -f markdown
python -B -X utf8 $search 'chart trend comparison accessibility' --domain chart -n 2
python -B -X utf8 $search 'keyboard navigation' --domain ux -n 2
python -B -X utf8 $search 'list state forms' --stack react -n 2
```

## Other candidates

The existing inventory already contained frontend-design, playwright-skill, accessibility-compliance-accessibility-audit, web-performance-optimization, code-review-checklist, python-pro and data-engineer. Their capabilities overlap with the two selected skills, local browser testing, dependency checks and numerical reference tests. No additional global packages were warranted. These alternatives were inventoried only, with no claim that their scripts were audited or executed.

## Applied design and verification · 17 December 2026

UI/UX Pro Max informed the dense franchise table, two-column bid review, tabular figures, search and filter placement, keyboard access and text equivalents for the statistical charts. Impeccable informed the content hierarchy, limited use of translucency, stable focus controls and original cricket-ground opening illustration. The desktop and phone reviews used real screenshots of the running client at the sizes in [QA](QA.md).

The first checks found a detached final role control, inconsistent spoken button names and an asynchronous checkbox that temporarily reverted. The revised role grid, native search label, stable control state and navigation to phone sections were tested again. The offline `detect --json src` command returned exit code 1 with one stylistic warning about widespread use of Inter. The review retained it for readable numeric tables and local font files. Manrope headings, the cricket-ball mark and the illustration provide the visual identity. Accessibility results are from axe and the browser workflows, recorded separately in the QA report. No automatic hooks were installed.
