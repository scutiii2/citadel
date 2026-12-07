---
name: ember-frontend-design
description: Use first when designing, building, restyling, or reviewing Citadel's Ember desktop or admin UI. Picks the right app, holds the cross-cutting rules and workflow, and points to the specific Ember skills for tokens, admin shell, shared components, page layouts, mobile and UX checks.
---

# Citadel frontend design

Entry point. Use the target app's `AGENTS.md` for routing, permissions, and API conventions. Reuse the target app's components and tokens before adding styles.

## Which skill to read

| Task | Skill |
|---|---|
| Colors, radius, type, controls, focus, theme | `ember-design-system` |
| Admin header, sidebar, panels, rows, drawers | `ember-admin-ui` |
| Existing components, composables, global classes | `ember-shared-components` |
| Ember task pages, workspaces, nav placement | `ember-page-layouts` |
| Narrow layouts, touch, keyboard, sheets, async state | global `mobile-ui` (Citadel specifics below) |
| Forms, contrast, semantics, scroll, hierarchy | global `ux-checks` |
| Header, sidebar, bottom nav bar, profile menu, usage indicator, drawers, portrait layout | global `app-shell` |
| Login, register, verify, connect, legal/help pages | global `auth-page` (reference code `apps/ember/src/components/auth/`) |
| New page, store, API call, or route | `ember-feature-scaffold` |

## Pick the app

| Page is for | App |
|---|---|
| User-facing chat and tools | `apps/ember` |
| Staff accounts, roles, and invites | `apps/portcullis_admin` |
| Agents, gateway connections, MCP servers, and tuning | `apps/legion_admin` |
| Admin pages owned by Armory, Stronghold, or Treasury | The corresponding `apps/*_admin` app |

Use the target app's permission rules for admin routes. Portcullis enforces permissions server-side.

## Rules that cost us before

Tokens, buttons, focus, Danger zone, busy state and motion: `ember-design-system`. Only rules found nowhere else are here.

- Every panel header carries a `PanelHelp` icon first among its tools: a click opens a popover saying what the panel is for. Add it to each new panel.
- No checkboxes in admin panels, drawers or settings: an on/off or a choice from a list is a `ToggleSwitch` (a `small` one in dense lists). A checkbox is only for a form acknowledgement or checklist, such as agreeing to a policy or confirming something was read.
- `radiusScale.test.ts` in each app fails on a literal radius.
- Scrollbar space is always reserved: every vertical scroll container (`overflow: auto`, `overflow-y: auto` or `scroll`) also sets `scrollbar-gutter: stable`, so a scrollbar that appears never pushes its content sideways. Add it in the same declaration block when writing a new scroller. Skip only small popovers and menus (`PanelHelp`, header popovers, `PopupMenu`), where a permanent gutter would look like a gap.

## Workflow

1. Use the approved design and scope already in the conversation. Implement an approved mockup when asked to proceed. When the layout is undecided, propose a concrete design with the files, reused components, and any dependencies before implementation.
2. Implement with existing components from `libs/citadel_ui`; add a missing shared piece there, not in the app.
3. Run `pnpm exec vue-tsc -b` and the nearest relevant tests for the touched app. Include `radiusScale.test.ts` when changing radius or layout styles. Follow the workspace testing budget.
4. Browser checks are manual: do not launch browser verification agents (`ember-feature-scaffold`). Tell the user which states to check.
5. States to list: desktop, 768px, 767px and 375px in Light and Dark. For admin panels, the last row's hover and focus corners and dirty/clean header geometry. For drawers, expand, shrink, scroll, confirmation and focus return.

## Review checklist

- [ ] Page belongs to the app that owns its domain
- [ ] Existing component reused (`libs/citadel_ui` first)
- [ ] Rows, search, loading/error/empty, danger zone, counters, retention and back buttons use the shared pieces table, no page-local copies
- [ ] Nav entry follows `ember-page-layouts`
- [ ] `ember-design-system` checklist and global `ux-checks` pass
- [ ] Type check and focused tests pass

## Mobile specifics (Citadel)

Add these to the global `mobile-ui` skill when working in Ember or an admin app.

- Tokens come from the target app's `style.css`; keep the orange accent. Reference screens: Notes (list/editor), Brains (scoped reader), Memory (row editing), Video Downloader (jobs/results).
- Breakpoint is 767/768px. Admin panel headers wrap search and its reserved Cancel and Save slots together onto a new line. The admin shell is header-controlled (`ember-admin-ui`); record drawers are full-height on the right.
- Viewport: `apps/ember/src/App.vue` sets `--app-viewport-height` and `--app-viewport-top` from `visualViewport` (with a `100dvh` fallback). The admin shell uses `100dvh` without that bridge.
- Global coarse-pointer CSS sets button minimum height only; width is not covered (`mobile-ui`).
