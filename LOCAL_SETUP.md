# Run code review on your own machine

You need Python 3.11 or later. Saved demos run directly in a browser. Fresh reviews also need a `llama-completion` executable and a local instruction-tuned GGUF model. Once those files are on disk, inference uses no hosted service, account, key, or internet connection. The browser talks only to the Python process on `127.0.0.1`.

## Install the runner

Download [llama.cpp b10786](https://github.com/ggml-org/llama.cpp/releases/tag/b10786). Choose macOS arm64 for Apple Silicon, macOS x64 for Intel, or the matching Ubuntu CPU archive for Debian 13. Keep the extracted executable with its accompanying libraries. Windows x64 can use the Windows CPU ZIP.

If a Linux prebuilt binary does not load on your system, build the same release with your system's compiler. The executable will be at `llama.cpp/build/bin/llama-completion`.

```sh
git clone --depth 1 --branch b10786 https://github.com/ggml-org/llama.cpp.git
cmake -S llama.cpp -B llama.cpp/build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF
cmake --build llama.cpp/build --config Release --target llama-completion --parallel 4
```

## Choose a model

Download the official [Qwen2.5-Coder-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/blob/f86cb2c1fa58255f8052cc32aeede1b7482d4361/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf) file, about 1.12 GB. Its SHA-256 is `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046`. A smaller [0.5B Q4_K_M checkpoint](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF/blob/ebb2015119c907b064c512bf053e945850b5875f/qwen2.5-coder-0.5b-instruct-q4_k_m.gguf) is available for lower-memory machines. Its SHA-256 is `1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32`.

## Use the demo or command line

From the project directory on macOS or Debian, substitute your actual paths below. If `llama-completion` is on your PATH, omit `--llama`.

```sh
python3 -m demo --live --model /path/to/model.gguf --llama /path/to/llama-completion
python3 cross_localization.py review --model /path/to/model.gguf --llama /path/to/llama-completion --limit 1
```

In the demo, choose **Try your own task**, generate Python, and then click **Audit generated code**. Live review gives predictions from your local checkpoint. **Show Jev’s review** on a saved example reveals a recorded response. You can open `index.html` directly for saved replay, or run `python3 -m demo` to regenerate it.

To review an existing Python file for a specified behavior, use the same two model flags with `cross_localization.py review --source your_script.py --requirement "Describe its expected behavior here"`. The reviewer returns a source line, `none`, or `unknown`. It never executes the source. Without `--source`, the CLI compares plain and paired-requirement prompts using 58 bundled cases, with four local model calls per case. Start with `--limit 1`. The benchmark reports top-1 hits, false flags and abstentions. These local scores are separate from the earlier hosted probability-based results.

The bundled cases are saved SpecCross localization edits derived from HumanEval+ and EvoEval Subtle. Their upstream notices are in [HumanEval](fixtures/HUMANEVAL-LICENSE) and [EvoEval](fixtures/EVOEVAL-LICENSE).

On Windows, use `py -3` in place of `python3`. You can also set `COE_MODEL` and `COE_LLAMA` before running `Start-Live-Demo.cmd`. Any platform can set these variables in place of the two flags.

### Regenerate oracle labels

Normal reviews use the bundled benchmark or your source file. Only `cross_localization.py prepare` executes candidate Python for research labels. It requires Linux with Bubblewrap. On macOS, use the bundled cases or regenerate inside a Debian VM. Extract the paper archive’s `work/spec_cross/prepared.json` and `work/spec_cross/oracle.json` into the matching workspace path before regenerating. The command writes `work/spec_cross/line_cases.json`. Pass that file to `review --cases` to use it.
