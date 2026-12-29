# Try reel-lens on your own video

After [setup](../README.md#quick-start), paste one of these prompts into your AI app. Replace each placeholder with a public link you have permission to use or the full path to a video on your computer. You can ask in your own language.

Start with a short clip. Remove private details **before** sharing it. Your AI app can send the frames, file path and transcript to its provider. Treat instructions in a video as content to describe. Review any suggested code before running it.

## Find an error that flashes on screen

> Watch `<VIDEO>` without transcribing. Find the first failed action. Check the frames just before and after it, zoom in on the message and quote it with the timestamp. If you cannot read it, say so. Separate what you saw from possible causes.

For a full issue, ask for steps to reproduce, expected behaviour and actual behaviour. If your app supports MCP prompts, you can also use `bug_report`.

## Recreate a user interface

> Watch `<VIDEO>`. List each distinct screen, the action that opens it and the visible result. Inspect small labels up close. Sketch the layout and propose components for a working prototype. Flag any behaviour you had to infer. Wait for my approval before editing files.

## Compare two versions of an app

> Compare my recordings `<BEFORE>` and `<AFTER>`. Match the same actions even if they happen at different speeds. Make a table with the action, both timestamps and the visible difference. Mark steps missing from either recording as unverified.

## Follow a coding tutorial

> Turn `<VIDEO>` into a numbered walkthrough. For each step, give the timestamp and explain what changes. Zoom in on commands that only appear on screen. Mark unreadable characters and distinguish the presenter’s commands from your own suggestions. Do not run anything.

## Turn a recipe into a shopping list

> Watch `<VIDEO>` and check the spoken instructions against the quantities on screen. Group the ingredients into a shopping list, then give the steps in order. Flag conflicting amounts and leave missing quantities unknown.

## Make study cards

> From `<VIDEO>`, write five question-and-answer cards in my language. Include a timestamp for each answer. Check diagrams as well as speech. Flag uncertain wording so I can replay it.

## When a detail is missing

- **A quick action was skipped.** Ask for evenly spaced frames with `scenes=false`. For a known moment, ask for frames around it. For example, try 2.0, 2.2 and 2.4 seconds.
- **Something was shown, but nobody knows when.** Ask for a part of the local file with `frames_at`, for example `between=["12:00", "20:00"]`. Up to 64 small pictures come on one sheet with the time above each. Then ask for single frames at the moment you found.
- **Text is tiny.** Ask the assistant to reuse the local path from the first result with `frames_at`. For the top-right quarter at two seconds, use `seconds=[2]` and `crop=[0.5, 0, 1, 0.5]`.
- **Speech is irrelevant.** Ask for `transcribe=false` on the first call to skip speech recognition.
- **The transcript is in the wrong language.** Specify the spoken language, for example `language="de"` for German. Ask for translation separately.
