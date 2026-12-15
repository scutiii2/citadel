# Citadel

Project note: `Brain/Projects/Citadel.md` in the Obsidian vault (`../../Brain/` from this folder; component notes sit beside it, e.g. `portcullis.md`).

## Agent instructions
This file is the one instruction file for every coding agent. Codex reads it directly; `CLAUDE.md` only imports it (`@AGENTS.md`) for Claude Code. Edit this file, never `CLAUDE.md`.

## Skills
Skills live only in `.agents/skills/` (Codex reads it). `.claude/skills` is a git symlink to `../.agents/skills`, so Claude Code reads the same files; there is nothing to sync. Edit through either path. On Windows a fresh clone needs Developer Mode and `git config core.symlinks true`, or `.claude/skills` becomes a plain text file.

## Frontend UI instructions
For UI work in `apps/ember` (the Windows app) or any admin app (`portcullis_admin`, `legion_admin`, `armory_admin`, `stronghold_admin`, `treasury_admin`), read `.agents/skills/ember-frontend-design/SKILL.md` first; it points to the specific skills (`ember-design-system`, `ember-admin-ui`, `ember-shared-components`, `ember-page-layouts`; global `mobile-ui` and `ux-checks` also apply). For mobile or responsive layouts, touch controls, virtual-keyboard issues, sheets or narrow-screen reviews, also read the global `mobile-ui` skill and the "Mobile specifics" section of `ember-frontend-design`. For login, register, verify, connect and legal/help pages also read the workspace `auth-page` skill (`../../.agents/skills/auth-page/SKILL.md`; reference code `apps/ember/src/components/auth/`). For the main wrapper after login (header, sidebar, bottom bar, profile menu, drawers, portrait layout) read the workspace `app-shell` skill (`../../.agents/skills/app-shell/SKILL.md`; runnable reference `reference/shell-mockup.html` inside it). The rulings in both skills, and the sizes (powers of 2), press-feedback, placeholder and dialog-focus rulings in `ember-design-system`, bind Codex the same as Claude. The mobile guide supplements the shared design; keep desktop behavior and the existing tokens and components coherent with it.

## Portcullis encryption key
Keep `ember-secrets.key` next to the Portcullis database. Migrate the original key before starting an upgraded instance; never read it from `.env` in application code.

## No reduced motion
Never add a reduced-motion setting, a `prefers-reduced-motion` media query or a reduced-motion test, in any app or doc. Animations always play. Remove one if found in code you touch. Repeats across every skill and plan: do not write it back in.

- Shared UI lives in `libs/citadel_ui` (`@citadel/ui`) and is the real source for every frontend, Ember included. Use an existing component, composable or style from there; if none applies, create it there and export it from `src/index.ts`, not in the app. Ember is in the pnpm workspace; move any remaining local copy of a library file to the library when you touch it.
