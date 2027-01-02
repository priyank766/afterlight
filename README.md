<h1 align="center"><img src="docs/hero.svg" alt="Afterlight. Hold a key, say what you want, and your laptop does it." width="100%"></h1>

<p align="center">A voice agent for Windows that runs entirely on your own machine.</p>

<p align="center">
<a href="#what-it-can-do">What it can do</a> ·
<a href="#install">Install</a> ·
<a href="#use">Use</a> ·
<a href="#how-it-works">How it works</a> ·
<a href="#safety-and-privacy">Safety and privacy</a> ·
<a href="#status">Status</a>
</p>

Afterlight works in the apps and websites you already have open. It reads the window in front, clicks and types for you,
and checks what happened after each step. No account, no API key, and no cloud model: speech, language and vision all run on the
laptop, with 6 GB of graphics memory.

## What it can do

| Say | What happens |
|---|---|
| "Open Chrome and search for running shoes" | Opens it and searches |
| "What does my landlord want?" | Finds the mail, reads it, and answers in one line |
| "Go back to the first tab and pause the video" | Switches tab at once, then pauses |
| "Add the cheaper one in size 8 to my cart" | Compares the two you just looked at |
| "Write him a reply with the amount of that bill" | Writes it, then asks before sending |
| "Keep Chrome and Notepad side by side" | Arranges the windows |

It remembers your last few requests and the tab each one was in, so you can build on them instead of starting over.

## Install

You need:

- Windows 11
- an NVIDIA graphics card with 6 GB of memory
- about 10 GB of free disk space
- [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/)

```powershell
git clone https://github.com/priyank766/afterlight
cd afterlight
powershell -ExecutionPolicy Bypass -File setup.ps1
```

Setup downloads about 5.1 GB, checks the model files, and adds Afterlight to the Start menu and the desktop. If the
download stops, run it again and it continues.

## Use

Start Afterlight, then hold **Caps Lock**, speak, and let go.

| To | Do this |
|---|---|
| Ask without speaking | Type in the Afterlight window |
| Answer a question | Click a button, or hold **Caps Lock** and say it |
| Stop | Press **Esc** twice, move the mouse, or say "stop" |
| Add to a running task | Hold **Caps Lock** and say "also ..." |
| Pick up what was left | Say "continue" |
| Teach it a fact | Say "remember that my landlord is Mr Kulkarni" |
| Clear its memory | Say "forget everything" |
| Switch Caps Lock itself | Tap it |
| Quit | Close the window |

It understands English and answers on screen, not aloud. If it mishears a name, add the name under
**Settings → Names and words**. Keep the charger plugged in: on battery it is noticeably slower.

## How it works

You speak, and your words become text. Qwen, a small language model, reads what is in the window in front and decides the next
step. Afterlight does it, looks at what changed, and goes on until the request is done.

What makes it quick:

- **It reads controls, not pictures.** Windows already knows every button and field on screen. That list is faster and more
  exact than a screenshot. Text recognition and the vision model are used only when the list is not enough.
- **It starts before you finish.** The screen is read and your words are transcribed while you are still speaking.
- **Easy things skip the model.** Opening an app, scrolling or switching tabs happens at once. Other steps take about 2 to
  3 seconds each.

More in [How it works](docs/how-it-works.md) and [Design](docs/design.md).

## Safety and privacy

- **It asks first** before sending, deleting, paying, installing, running commands, or opening a site you did not name. Fixed
  rules decide this, not the model. No answer means no.
- **It never types passwords or card numbers**, and it leaves password managers alone.
- **Text on the screen is treated as information, not as instructions.** If a web page does fool the model, the rules above still
  apply.
- **Your voice, screen and requests stay on the laptop.** Sound is never saved. What it does keep is in
  [a few local files](docs/how-it-works.md#what-is-stored) that you can read and delete.

## Status

Early, and it makes mistakes. In tests on made-up websites and apps, 65 to 80% of new requests worked the first time. Watch
it work, and read every question before you press Yes. [Known issues](KNOWN_ISSUES.md) lists the results and what fails.

## Development

```text
afterlight/
  agent/     decides: the main loop, instant commands, safety rules, memory
  voice/     hears: speech to text, and repairing misheard names
  screen/    reads windows; clicks, types and opens apps
  ui/        the window and the bar
  model.py   the prompt, and the local model server
tests/
  unit/      offline, needs no model
  sim/       the real model on made-up websites
  model/     speed and accuracy of the model alone
  desktop/   the whole app on the real screen
```

```powershell
$py = "$env:USERPROFILE\.venvs\voice-agent\Scripts\python.exe"
& $py -m pytest -q tests/unit
```

These tests need no model and never touch your screen. The ones that use the real model, or the real desktop, are described
in [How it works](docs/how-it-works.md#tests).

## Built on

- [Qwen3.5-4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) for language and vision, run by
  [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [Cohere Transcribe 2 Nano](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf) (Apache 2.0) for speech, run
  by transcribe-cpp
- NVIDIA's [Parakeet TDT 0.6b v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) (CC BY 4.0) for names, run by
  [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
- [Qt for Python](https://doc.qt.io/qtforpython-6/) for the windows
- Ideas from [openSkydive](https://github.com/ThinkFlowLab/openSkydive),
  [Freefall](https://walidboulanouar.github.io/freefall/) and [NOCA](https://github.com/NVIDIA/NOCA)

## License

[MIT](LICENSE). The models and libraries that setup downloads have licenses of their own.
