# The 21 Problems and How We Solve Them

This covers all 21 problems that come up when serializing web fiction with AI (A memory and continuity, B characters, C genre conventions, D workflow).
The server does not judge whether a story is good or bad. So for each problem we assign the server one of the three roles below.

| Approach | Meaning |
|---|---|
| Block | If records contradict each other, do not save |
| Alert | Find suspicious spots and return them as a list. The AI and the author decide whether to fix them |
| Material | Put the standards and facts the writing AI needs into the context |

For problems that depend on writing quality, such as style, hooks, and clichéd plots (9, 13, 14, 17, 21), we write "reduce" rather than "solve". Final quality depends on the model that writes the text.

## A. Memory and continuity

| # | Problem | Approach | How | Tool | Phase |
|---|---|---|---|---|---|
| 1 | Settings collapse | Material, Block | Put character settings into the context. Locked settings cannot be changed (problem 18) | character, context_for | 1 |
| 2 | Relationships revert | Material | Record relationships per episode. Put the current relationships and the episode they changed in into the context | commit_episode, state | 1 |
| 3 | Items and locations drift | Block, Material | Reject moving an item from a character who does not own it. Record each character's current location and put it into the context | commit_episode, state | 1 |
| 4 | A character knows what they should not | Material | Record who knows which facts. Put **"what this character does not know yet"** into the context | commit_episode, context_for | 3 |
| 5 | A departed character reappears | Alert | Record exits and deaths. Alert when a character appears without a return record, or when their name shows up in the text | commit_episode, check_draft | 1 |
| 6 | Foreshadowing is forgotten | Material, Alert | Record planting and paying off foreshadowing. When planning the next episode, alert about old unresolved foreshadowing | world, plan_next | 3 |
| 7 | Cost growth and summary distortion in a long serial | Material | A constant-size context regardless of episode count. No repeated summarizing; it is assembled fresh from the graph every time | context_for | 1 |

## B. Characters

| # | Problem | Approach | How | Tool | Phase |
|---|---|---|---|---|---|
| 8 | Voices converge, honorific levels get mixed | Material, Alert | Record **speech level and forms of address** for each relationship and put them into the context. Alert when the speech level changes without a relationship change | commit_episode, context_for | 2 |
| 9 | Personality turns bland | Material | Add a **"never does"** field to characters. Put it into the context and the revision checklist | character, review prompt | 2 |
| 10 | The growth story goes off track | Material, Block | Record revealed traits and changed traits separately. A changed trait is rejected if it has no triggering event | commit_episode, state | 1 |
| 11 | Minor characters are disposable | Material | Register minor characters automatically, promote them to supporting when they reappear, and put their first impression into the context | commit_episode | 1 |

## C. Genre conventions

| # | Problem | Approach | How | Tool | Phase |
|---|---|---|---|---|---|
| 12 | The rhythm of payoff and frustration breaks | Alert | Record resolution and tension for each episode. Compute the gap between payoffs and the number of consecutive frustration episodes | report(metrics), plan_next | 3 |
| 13 | The hook at the end of an episode is weak | Alert | Record the hook of each episode's last scene. Alert when there is no hook or the last paragraph ends in a wrapping-up tone | check_draft, report(metrics) | 2 |
| 14 | The style differs from web fiction | Alert, Material | Check for long sentences, long paragraphs, direct statements of emotion, and translationese. Put genre-specific style notes into the context | check_draft, work | 2 |
| 15 | The length is off | Alert | Length check, and a check for repeated sentences or phrases | check_draft | 2 |
| 16 | Status-window numbers are wrong | Material, Alert | Record status-window values per episode. Alert when a notation in the text such as "Level: 13" differs from the record | commit_episode, check_draft | 3 |
| 17 | The plot is predictable | Material | When planning the next episode, show recent episodes' event types and mark repeating types. At branch points, provide the rationale for five directions of options | plan_next | 3 |

## D. Workflow and rights

| # | Problem | Approach | How | Tool | Phase |
|---|---|---|---|---|---|
| 18 | The author loses control | Block | The author locks characters or setting items. A record that changes a locked item is not saved and is returned as "author confirmation needed" | character, world, commit_episode | 4 |
| 19 | Unclear how far an edit spreads | Alert | When an episode is edited, reapply the records from the start to rebuild the state, and return the list of later episodes that are affected | revise_episode | 4 |
| 20 | Hard to prove AI use | Material | Record the author of the text, the source of each setting (author/AI), and who picked the options, and output them as a report | report(ai_usage) | 4 |
| 21 | Reader backlash ("AI feel") | Alert | Check for expressions AI commonly uses. Make it possible to disclose AI use transparently (problem 20) | check_draft | 2 |

## Tools (10)

| Tool | What it does | Related problems |
|---|---|---|
| `work` | Create a work (genre preset: style notes, target length, recommended payoff interval), look it up | 14, 15 |
| `character` | Register, edit, look up, and lock characters | 1, 9, 11, 18 |
| `world` | Register, look up, and lock items, locations, facts, foreshadowing, and the status window | 3, 4, 6, 16, 18 |
| `plan_next` | Progress, whether this is a branch point, unresolved foreshadowing, payoff interval, repeating event types | 6, 12, 17 |
| `context_for` | Writing context (relationships, speech level, location, what is known and unknown, status window, never-does, style notes) | 1-4, 7-9, 14, 16 |
| `check_draft` | Check a draft before saving (length, style, AI feel, hook, departed characters, status-window numbers, repetition) | 5, 13-16, 21 |
| `commit_episode` | Record an episode (lock check, integrity check, promotion, omission warning) | 1-6, 8, 10-12, 16, 18 |
| `revise_episode` | Edit an episode, rebuild state, list the impact | 19 |
| `state` | Point-in-time lookup: characters, relationships, items, locations, knowledge, foreshadowing, status window | 2, 3, 4, 10 |
| `report` | Episode summaries, web-fiction metrics, AI usage record | 12, 13, 20 |

MCP prompts
- `/next`: plan_next -> options -> context_for -> writing -> check_draft -> revision -> commit_episode
- `/review`: turns each character's core personality, never-does, speech, and honorific relationships into a checklist so the AI revises its own draft (8, 9)

## Build order (Korea time, December 13)

Stack the phases so that we can demo up to the earlier phases even if the later ones slip.

| Phase | Time | What we build | Problems solved |
|---|---|---|---|
| 1 | ~10:30 | work, character, commit_episode (relationships, items, location, exit, growth, new characters), state, context_for, tool call log | 1, 2, 3, 5, 7, 10, 11 |
| 2 | ~14:30 | check_draft, honorifics and forms of address, never-does, /review | 8, 9, 13, 14, 15, 21 |
| 3 | ~18:30 | world, knows/hides/believes, foreshadowing, status window, arcs and stages, item omission warning, episode tags and metrics, plan_next | 4, 6, 12, 16, 17 |
| 4 | ~21:00 | Locks, autonomy level and author confirmation, published-episode marking, episode edit and rebuild, AI usage report | 18, 19, 20 |
| Parallel | After phase 1 ends | A separate agent writes the extraction evaluation set (5 synthetic episodes, ground-truth labels). Measure accuracy after phase 4 | |
| Wrap-up | 21:00-00:00 | Demo video, README, submission | |

- **The graph must grow with every episode.** The host AI that just wrote the text builds the extraction JSON and passes it to `commit_episode` (the server does not call an LLM). To prevent skipped records, `plan_next` and `context_for` return "Please record episode N first" instead of the context when the previous episode is not recorded (phase 1).
- To support episode edits (problem 19), we build on the principle from the start that **"all state is built by reapplying records (Change) in episode order."** Then commit and revise use the same apply function.
- If phase 4 is not finished by 21:00, stop there and shoot the demo. The submission deadline is 01:00 on the 14th, so submitting at 00:00 leaves 1 hour of slack. Problems left out are listed in the README as "next steps".

## Comparison with the initial planning spec

### In the spec and also in this plan
The writing loop (plan -> context -> write -> record -> result summary), five-direction options at branch points, character structure (aliases, tier, personality, backstory, arc, lock, source), revealed and changed traits, automatic minor-character registration and promotion to supporting, items, locations, facts, foreshadowing, status window, record reapplication and idempotency, integrity checks, record omission warnings, constant-size context, payoff and frustration metrics, hooks in the first 3 episodes, the last scene of the paywall-conversion episode, AI usage report, `/new_novel` and `/next` prompts

### New in this plan
Draft checking (`check_draft`, built), revision checklist (`review` MCP prompt, built), recording of honorifics and forms of address, never-does, character location movement, marking of repeating event types

### Deferred, then added back

| Item | Spec section | Why it was added back | Reduced form | Phase |
|---|---|---|---|---|
| Arcs and four-part stages (Arc, Stage) | 6.2, 8 | The skeleton of web-fiction structure. Branch-point judgment and the "current arc" in the context depend on it | Only arcs and stages, no Part. Each has a start episode, end episode, goal, and summary | 3 |
| Hides and believes (HIDES, BELIEVES) | 6.3 | The core of regression and possession stories (hiding an identity, believing something false). Bundled with problem 4 | Same edge as knows, only a different kind | 3 |
| Item-name omission warning in the text | 7.4 | A gap in problem 3 (item contradictions) | Same method as the character omission warning | 3 |
| Published-episode marking and contradiction blocking (`publish`) | 7.3 | The web-fiction reality that a published episode cannot be changed. The basis for episode edits (problem 19) | A published episode cannot be edited; if a character who exited in a published episode appears without a return record, saving is rejected | 4 |
| AI autonomy level and author confirmation (`confirm_fields`) | 3.3, 4.1 | The core of author control (problem 18). Maps directly onto the "human oversight" of the Human+Tech special track | 3 autonomy levels, a pending-confirmation list, approve and reject | 4 |
| Tool call log (ToolCall) | 11 | Evidence for the AI usage report (problem 20) | Every tool call is logged with time, tool, and summary | 4 |
| Extraction evaluation set | 12 | The basis for the judges' question "how do you know the graph is right?" | 5 synthetic episodes with ground-truth labels. A separate agent builds it in parallel with coding | Parallel |

### Postponed (after the hackathon)

| Spec item | Spec section | Why it was postponed |
|---|---|---|
| Progress modes (thorough, default, immersive) | 3.2 | A host prompt can stand in for it |
| Part, `/arc_close`, `report(arc)` | 6.2, 10 | Arcs and stages alone are enough to express structure |
| Scene-level records (Scene) | 6.2 | We record per episode. The per-scene author is replaced by the per-episode author |
| Choice-recording tool (`choose`), Choice node | 6.2, 10 | Who picked the option is recorded together in commit |
| World elements, world rules, themes (Setting, Rule, Theme) | 5.1 | Not directly tied to the 21 problems |
| Past-event node (SHAPED_BY) | 6.3 | The past is stored as a character property |
| Event location and item-used links (AT, USES) | 6.3 | Replaced by location-move and item-move records |
| Charm-point exposure metric | 9 | Not directly tied to the 21 problems |
| 5 genre presets, beat templates | 5.2 | Only 1: regression/possession |
| Predefined queries (`query`) | 10 | Replaced by point-in-time lookup (`state`) |
| MCP resources (`novel://...`) | 10 | Tools are enough |
| Full-text search index of the text | 6.4 | No search feature |
| Extraction evaluation set of 10 | 12 | Reduced to 5 and built first |
| Asking when promoting supporting -> lead | 4.3 | The autonomy level applies first only to new characters and setting confirmation |
| Web UI, embedding search, author style samples, independent extraction comparison | 13 | Later phases from the start |
