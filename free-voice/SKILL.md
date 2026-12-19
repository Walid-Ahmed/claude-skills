---
name: free-voice
description: Make voiceovers, narration or spoken audio (WAV) from text with Google Gemini TTS on the free tier, and design or pick voices. Use whenever the user asks for a voice, voiceover, narration, read-aloud, audio version of a script, or says "pick a voice".
---

# free-voice

## First-time setup (do this when key.txt is missing or empty)

Run `voice.py where` first. If it says the key file is EMPTY, set things up before making any audio. Keep it to 3 short steps in simple words. The user does the Google steps themselves; never create the key, sign in or copy it from the clipboard for them.

1. Check `python3 --version` works (macOS: offer `xcode-select --install` if it doesn't). Create the key file at the path `where` printed (`touch`, then `chmod 600`), open it in a text editor (`open -e` on macOS), and open https://aistudio.google.com/apikey in the browser.
2. Tell the user:
   - Make a **new Google project just for this**, with **no billing** (in the key dialog's project dropdown choose "Create project", or create one at console.cloud.google.com and import it). Don't use a project a real app uses: billing would make requests paid, and quotas are shared per project.
   - Click **Create key**, name it `free-voice`, copy it, paste it into the open `key.txt` and save. Don't paste the key into the chat.
3. When they say it's saved, check with `voice.py where` (never print the key), run a short `say` test and open it, then run **Pick a voice** below.

Mention once: on the free tier Google may use the text to improve its products, so nothing private. Free-tier daily limits for TTS aren't published; the user can see theirs at https://aistudio.google.com/rate-limit.

Everything runs through `voice.py` in this skill's folder (Python 3 standard library only). Call it by its full path, `python3 <this skill's folder>/voice.py <command> ...`, from any working directory.

The key, settings and audio live in a **data folder**: the skill folder itself if it was copied to `~/.claude/skills/free-voice/`, otherwise `~/.free-voice/` (for plugin installs, so updates never wipe the key). `voice.py where` prints the data folder, the key file path and whether it has a key.

| Command | What it does |
|---|---|
| `say "TEXT"` or `say -f script.txt [-o out.wav] [--voice NAME] [--style "calm, slow"]` | Make a WAV (24 kHz mono). Prints the file path and which model was used. |
| `voices` | The 30 studio voices, the user's own voices and the default voice. |
| `list --search deep --gender male --lang en-US` | Search Google's library of 200+ extra voices (use the `id`). |
| `design --name NAME --desc "1-2 sentences" --gender male --lang en-US` | Create a custom voice (free; doesn't count as a speech request). Saves a preview WAV and stores it in voices.json. |
| `delete NAME_or_voice_id` | Delete a custom voice. |
| `default NAME` | Set the default voice (config.json). |
| `usage` | Today's requests per model, and which models are out of quota. |
| `where` | Where the key, settings and audio are kept, and whether a key is set. |

## Rules

- Send the whole script in ONE `say` call; never one call per sentence. voice.py splits only text over ~1,200 words.
- Write numbers as words. Inline tags go straight into the text in angle brackets: `<sigh>` `<laugh>` `<chuckle>` `<breath>` `<whispers>` `<short pause>` `<long pause>`. Don't put "Narrator:" prefixes or stage directions in the text; they get read aloud.
- `--style` takes a few words ("warm and unhurried").
- Models are tried in this order: gemini-3.8-flash-tts, gemini-3.8-flash-lite-tts, gemini-3.1-flash-tts-preview, gemini-2.5-flash-preview-tts. A 429 under a minute is retried; a longer one moves on to the next model. Custom `voice_...` voices only work on the two 3.8 models. Google doesn't publish free-tier daily limits for TTS, so voice.py trusts Google's 429 answers, not a hard-coded count.
- Tell the user in one line which voice and model were used, and open the WAV with `open <path>`.
- Never print, echo or log key.txt or the API key.
- Free tier: Google may use the text to improve its products. Don't voice private or client material on this key.

## "Pick a voice"

1. Ask in one line what they want (e.g. "deep calm narrator").
2. Run `design` 3 times with 3 different fitting descriptions (previews are free).
3. Pick 2 fitting studio voices and make one short `say` sample each with `--model gemini-2.5-flash-preview-tts`.
4. Build `voices.html` in the data folder: name, description and an `<audio controls>` player for each of the 5. Open it and wait for the user's choice.
5. Run `default <choice>`, then `delete` the custom voices they didn't pick.
