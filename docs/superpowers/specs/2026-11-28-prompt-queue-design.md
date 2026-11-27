# Prompt queue

## Goal

While an answer is being written, the user can queue the next prompts. The server runs them one after another, also while Ember is closed.

## Decisions

| Question | Decision |
|---|---|
| Where the queue lives | On the server (Stronghold), one queue per chat. |
| What starts the next prompt | The answer before it, when it succeeds. There is no background worker. |
| Stopped or failed answer | The queue pauses until the user presses Resume. |
| Approval needed while the user is away | The queued prompt waits for the user, up to 24 hours. |
| Managing queued prompts | Edit, remove, reorder, clear, resume. |

## Behaviour

### Adding

- While an answer is running, `Ctrl+Enter` (`Cmd+Enter` on a Mac) queues the typed prompt. A **Queue** button beside Stop does the same, for touch screens.
- With nothing running, `Ctrl+Enter` sends normally. Plain `Enter` during an answer does nothing, as today.
- A chat's queue holds at most 10 prompts and at most 2 MB of text.
- Slash commands cannot be queued. Prompts with attached files can.

### Running

- When an answer succeeds, the first queued prompt starts, with Ember open or closed.
- A queued prompt keeps the settings it was queued with: caveman, independent, plan, lean plan, exact context, approval mode, allowed tools, read-only approval, questions and elicitation.
- Permissions, forced approval, tool access, switched-off agents, private extensions, response limits and usage limits are read when the prompt runs. Free resets follow the account's automatic-use setting.
- A queue never uses more than one of the account's running slots.

### Pausing

The queue pauses when an answer in its chat is stopped or fails, when Stronghold restarts, when a usage limit blocks the next prompt, when the account is disabled or loses chat access, when no agent can be reached, when the next prompt cannot be saved, or when an approval or question waited 24 hours.

A paused queue shows the reason and **Resume**. While it is paused the user can still send prompts directly, and the queue stays paused. A prompt added to a paused queue waits with the others.

Resume starts the first prompt if the chat has no running answer. If an answer is running, Resume only removes the pause, and the queue continues when that answer succeeds.

### Chat actions

Deleting a chat (also with its folder, with all chats, or with the account) and clearing a chat remove its queue. Summarize, retry and regenerate leave it. A branch does not copy it. A shared chat does not show it. Files named by queued prompts are kept like other chat files, until the chat is removed.

### Security

Queued prompts keep running after the user logs out or changes the password. That is the purpose of a server queue. Disabling the account, removing its chat permission, or **Clear queue** stops them. Portcullis still issues a sign-in token only while an answer of the account is running. The browser can never set the permission fields of a queued turn.

## Server

### Stronghold

**Storage.** A new Treasury collection `chat_queues`, one document per chat, keyed `<owner uid>:<chat id>`: `owner`, `chat_id`, `items` in run order (`id`, `text`, `options`, `queued_at`) and `paused` (`null`, or a reason code and a message). Reason codes: `stopped`, `failed`, `restart`, `limit`, `refused`, `unavailable`, `unsaved`, `waited`. Every change of one chat's queue happens under that chat's lock.

**Parts.**

- A queue store that only reads and writes queue documents.
- A turn starter, taken out of the start route, that does the usage check, saves the question, builds the turn options and starts the turn. The route and the queue both use it.
- A queue runner that the turn registry calls when an answer ends. It decides to start the next prompt or to pause.

**Order at the end of a successful answer.** The answer is saved. While the turn still counts as running, the runner asks Portcullis for a token and the account's current permissions. It then checks usage, saves the queued question to the chat, removes it from the queue, publishes the old turn's final event with `next: true`, and starts the next turn in the same slot. A prompt leaves the queue only after the chat saved it. If any step fails, the final event carries no `next`, and the queue pauses with the matching reason.

**Routes** (all for the requester's own chat):

| Route | Does |
|---|---|
| `GET /turns/{chat_id}/queue` | Returns `items` and `paused`. |
| `POST /turns/{chat_id}/queue` | Adds a prompt. If nothing is running and the queue is empty and not paused, starts it at once and says so. |
| `PUT /turns/{chat_id}/queue/order` | Takes the item ids in their new order; 409 when they are not exactly the queued ones. |
| `DELETE /turns/{chat_id}/queue/{item_id}` | Removes one prompt; 404 when it already started or was removed. |
| `DELETE /turns/{chat_id}/queue` | Clears the queue and its pause. |
| `POST /turns/{chat_id}/queue/resume` | Removes the pause and starts the first prompt when possible. |

A full queue answers 409 with "The queue holds 10 prompts. Remove one first." A queue over 2 MB answers 413.

**Other rules.**

- A queued turn is one the runner or Resume starts from the queue. A prompt that `POST` starts at once is an ordinary turn, because the user is there.
- A queue that becomes empty loses its pause.
- At startup every non-empty queue that is not paused is paused with `restart`.
- A queued turn marks its snapshot and events with `queued: true`.
- In a queued turn, an approval or question that ends with `timeout` stops the turn and pauses the queue with `waited`.
- Adding a prompt adds the file ids it names to the chat's file holds, together with the ids of the transcript, so a newer hold call never drops older ids.

### Portcullis

- Forwards the queue routes under `/api/chats/{chat_id}/queue` with the chat permission check, and adds the `trusted` block to `POST` and resume, as it does for a turn.
- `POST /internal/requester-token` also returns the account's current `forced_approval`, `tools_execute` and chat access. It keeps its rules: usable account only, and only while an answer is running.

### Legion

- `ask` takes `long_wait`. With it, approvals and the agent's own questions wait 24 hours.
- A waiting approval sends a `keepalive` event every 20 seconds, as a waiting question already does.
- `status` reports `long_wait`. Stronghold sends the option only to an agent that reports it. Otherwise the 4-minute rule stays.
- Elicitations keep their 10-minute limit. A delegated specialist still cannot ask for approval.

## Ember

- **Queue list** above the message box, shown only when the chat has queued prompts: the heading `Queued (n)`, **Clear queue** (confirmed), and per row a drag handle, number, one line of text, file count, **Edit** and remove. Reorder by drag or `Alt` + arrows. A long list scrolls inside itself. Touch targets are 44 px on narrow screens.
- A paused queue shows an icon, the reason and **Resume**. A queued turn that waits shows "Waiting for your answer", and its approval card says 24 hours.
- **Edit** works only when the box is empty. It removes the prompt on the server first, then puts it in the box. If the prompt already started, Ember says so and changes nothing.
- While an answer runs, **Queue** appears beside Stop when the box has text. It is off, with the reason, for a slash command or a full queue. The hint line reads "Enter to send · Ctrl+Enter to queue · Shift+Enter for a new line".
- The box is cleared only after the server took the prompt. A failed queue action keeps the text and offers retry.
- When a final event says `next: true`, Ember reloads the chat and the queue and follows the new answer. Other devices pick up queue changes when the chat refreshes.
- Against a server without the queue routes, Ember shows no queue controls.

The list is a new component in `libs/citadel_ui`. `useReorder` moves to the library with it.

## Testing

| Area | Covered |
|---|---|
| Stronghold | Next prompt on success; each pause reason; restart; limits; permission refusal; routes; file holds; queue removal with the chat. |
| Portcullis | The token answer's permissions; the forwarded routes and their `trusted` block. |
| Legion | The long wait, its keep-alive, and the unchanged default. |
| Ember | Keys, Queue button, list actions, store, following the next answer, one browser test. |

A wait longer than the token lifetime and the agent read timeout is tested with a fake clock.

## Delivery

1. Stronghold and Portcullis.
2. Legion long wait, and Stronghold's use of it.
3. Ember, installer and publish.

The server needs a rebuild of Stronghold, Portcullis and Legion. Older Ember versions keep working.

## Not included

Queued slash commands, approval requests from specialists, editing a prompt inside the list, and restarting a queue by itself after a server restart.
