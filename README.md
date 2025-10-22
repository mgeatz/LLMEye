# LLMEye - Local LLM Performance Monitor

A real-time monitoring tool for tracking performance metrics of your local LLM models running on Ollama. LLMEye acts as a transparent proxy that intercepts API requests and provides a beautiful terminal dashboard with comprehensive performance analytics.

**Features:** OpenAI-compatible API support, real-time metrics, latency breakdown, token tracking, and session statistics.

---

## 🚀 Quick Start

### Prerequisites
- Python 3.8+
- Ollama installed ([ollama.ai](https://ollama.ai))

### Installation (60 seconds)

```bash
# Clone/navigate to the repository
cd llmeye

# Run the startup script (handles everything automatically)
./start_llmeye.sh
```

The script will:
- ✅ Create a virtual environment
- ✅ Install dependencies
- ✅ Start Ollama (if needed)
- ✅ Launch the monitoring dashboard

### Configure Your IDE

**Change your IDE's Ollama host to:** `http://localhost:11435`

**Examples:**

<details>
<summary>Continue.dev / Cline</summary>

```json
{
  "models": [
    {
      "title": "Llama 3.2",
      "provider": "openai",
      "model": "llama3.2",
      "apiBase": "http://localhost:11435/v1"
    }
  ]
}
```
</details>

<details>
<summary>Environment Variable</summary>

```bash
export OLLAMA_HOST=http://localhost:11435
```
</details>

<details>
<summary>Python with OpenAI SDK</summary>

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:11435/v1",
    api_key="not-needed"
)

response = client.chat.completions.create(
    model="llama3.2",
    messages=[{"role": "user", "content": "Hello!"}]
)
```
</details>

### Test It

```bash
# Test with Ollama format
curl http://localhost:11435/api/generate -d '{
  "model": "llama3.2",
  "prompt": "Say hello!"
}'

# Test with OpenAI format
curl http://localhost:11435/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama3.2",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'
```

Watch the metrics appear in real-time! 📊

---

## 📚 Setup Options

### Option 1: Simple Mode (Recommended)

**Best for:** First-time users, single IDE setup

```bash
./start_llmeye.sh
```

Then configure your IDE to use `http://localhost:11435`.

**Configuration:**
- Ollama: `http://localhost:11434` (unchanged)
- LLMEye proxy: `http://localhost:11435`
- Your IDE: Point to `:11435`

**Pros:**
- ✅ Simple and straightforward
- ✅ No system-level changes
- ✅ Works on all platforms (macOS, Linux, Windows)
- ✅ Easy to disable (just change IDE config back)

**Cons:**
- ⚠️ Requires one-time IDE configuration change
- ⚠️ Each application needs to be configured separately

---

### Option 2: Transparent Mode (Advanced)

**Best for:** Multiple applications, no config changes desired

```bash
./start_llmeye.sh --transparent
```

No IDE configuration needed - your apps stay pointed at `:11434`!

**What happens:**
- Ollama moved from port 11434 → 11400
- LLMEye proxy runs on port 11434 (standard Ollama port)
- All traffic to `:11434` is automatically captured

**Pros:**
- ✅ No IDE reconfiguration needed
- ✅ Works with multiple applications simultaneously
- ✅ Completely transparent to your workflow

**Cons:**
- ⚠️ macOS only (would need `iptables` on Linux)
- ⚠️ Requires manual Ollama port management
- ⚠️ More complex setup

**Stopping:** Press `Ctrl+C` to stop. The script automatically cleans up and provides instructions to restart Ollama normally.

---

### Option 3: Manual Setup

For complete control without scripts:

```bash
# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Start LLMEye (Ollama should already be running on :11434)
python3 llmeye.py --ollama-host http://localhost:11434 --proxy-port 11435
```

Then configure your IDE to use `http://localhost:11435`.

**Advanced Configuration:**

```bash
python3 llmeye.py [OPTIONS]

Options:
  --ollama-host HOST     Ollama API host (default: http://localhost:11434)
  --proxy-port PORT      Proxy server port (default: 11435)
  --refresh-rate RATE    Dashboard refresh rate in seconds (default: 1.0)
```

**Examples:**

```bash
# Custom ports
python3 llmeye.py --ollama-host http://localhost:11400 --proxy-port 8080

# Faster dashboard updates
python3 llmeye.py --refresh-rate 0.5

# Combined configuration
python3 llmeye.py --ollama-host http://localhost:11434 --proxy-port 11435 --refresh-rate 2.0
```

---

## 📊 Dashboard

Once running, you'll see a live terminal dashboard:

```
┌─────────────────────────────────────────────────────────────────┐
│                LLMEye - Local LLM Performance Monitor            │
├─────────────────────────────────┬───────────────────────────────┤
│  LATENCY BREAKDOWN (Avg)        │  SESSION STATISTICS           │
│  ─────────────────────          │  Duration: 00:15:23           │
│  Prompt Processing: 0.145s      │  Total Requests: 42           │
│  First Token: 0.234s            │  Successful: 42               │
│  Generation: 2.341s             │  Error Rate: 0.0%            │
│                                 │                               │
│                                 │  Total Tokens: 52,341        │
│                                 │  Input: 12,450               │
│                                 │  Output: 39,891              │
│                                 │                               │
│                                 │  Avg Inference: 3.21s        │
│                                 │  Avg TPS: 48.3               │
├─────────────────────────────────┴───────────────────────────────┤
│  RECENT REQUESTS                                                │
│  ─────────────────────────────────────────────────────────────  │
│  Time     Model           Tokens    TPS    Latency    Status   │
│  14:23    llama3.2        1,234     45.2   3.21s      OK       │
│  14:22    mistral         892       52.1   2.89s      OK       │
│  14:21    llama3.2        2,103     43.8   4.12s      OK       │
└─────────────────────────────────────────────────────────────────┘
```

---

## 📈 Metrics Tracked

### Request-Level Metrics
- **Inference Time**: Total time from request to completion
- **Tokens Per Second (TPS)**: Generation speed (output tokens / generation time)
- **Latency Breakdown**:
  - Prompt processing time
  - First token latency (time until generation starts)
  - Generation time
- **Token Usage**: Input, output, and total token counts
- **Model & Configuration**: Model name, temperature, context length

### Session Metrics
- **Session Duration**: Total runtime of monitoring session
- **Request Counts**: Total, successful, and failed requests
- **Error Rate**: Percentage of failed requests
- **Cumulative Tokens**: Total input, output, and combined tokens processed
- **Averages**: Average TPS and inference time across all requests
- **Model Usage**: Breakdown of requests per model

---

## 🔌 API Compatibility

LLMEye supports both Ollama native and OpenAI-compatible APIs:

### Supported Endpoints

**OpenAI Format:**
- `/v1/chat/completions` - Chat completions (streaming & non-streaming)
- `/v1/completions` - Text completions (streaming & non-streaming)
- `/chat/completions` - Chat without `/v1` prefix
- `/completions` - Completions without `/v1` prefix

**Ollama Native:**
- `/api/generate` - Generate completions
- `/api/chat` - Chat completions
- `/api/tags` - List available models

### Usage Examples

<details>
<summary>Python with OpenAI SDK</summary>

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:11435/v1",
    api_key="not-needed"  # Ollama doesn't require auth
)

# Chat completion
response = client.chat.completions.create(
    model="llama3.2",
    messages=[{"role": "user", "content": "Hello!"}]
)
print(response.choices[0].message.content)

# Streaming
stream = client.chat.completions.create(
    model="llama3.2",
    messages=[{"role": "user", "content": "Tell me a story"}],
    stream=True
)

for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")
```
</details>

<details>
<summary>Python with Ollama library</summary>

```python
import ollama

# Point to the proxy instead of Ollama directly
client = ollama.Client(host='http://localhost:11435')

response = client.chat(
    model='llama3.2',
    messages=[{'role': 'user', 'content': 'Hello!'}]
)
print(response['message']['content'])
```
</details>

<details>
<summary>LangChain</summary>

```python
from langchain.llms import Ollama

llm = Ollama(
    base_url="http://localhost:11435",
    model="llama3.2"
)

response = llm("What is the capital of France?")
print(response)
```
</details>

<details>
<summary>curl Examples</summary>

```bash
# OpenAI chat format (streaming)
curl http://localhost:11435/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama3.2",
    "messages": [{"role": "user", "content": "Hello!"}],
    "stream": true
  }'

# OpenAI completion format (non-streaming)
curl http://localhost:11435/v1/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama3.2",
    "prompt": "Once upon a time",
    "stream": false
  }'

# Ollama native format
curl http://localhost:11435/api/generate -d '{
  "model": "llama3.2",
  "prompt": "Why is the sky blue?"
}'

# List models
curl http://localhost:11435/api/tags
```
</details>

---

## 🔧 Troubleshooting

### "Connection refused" when starting

```bash
# Check if Ollama is running
curl http://localhost:11434/api/tags

# If not, start it
ollama serve
```

### "Port already in use"

```bash
# Find what's using the port
lsof -i :11435

# Kill it if needed
lsof -ti:11435 | xargs kill -9

# Or use a different port
python3 llmeye.py --proxy-port 8080
```

### Dashboard not updating

- Verify your IDE/app is pointing to the proxy port (`:11435` in simple mode)
- Check the terminal for request logs - you should see messages like `→ /api/chat request received`
- Try the curl test commands to verify the proxy is working
- Increase refresh rate: `--refresh-rate 0.5`

### Models not showing up

- Ensure you're using monitored endpoints (`/api/generate`, `/api/chat`, or `/v1/chat/completions`)
- Other endpoints are passed through but not monitored
- Check if requests are actually being sent by your application

### Transparent mode not working (macOS)

- Ensure you have `sudo` access (required for port forwarding)
- Check if Ollama started on port 11400: `lsof -i :11400`
- Review logs: `cat /tmp/ollama.log`

---

## 🏗️ Architecture

```
Your Application
      ↓
LLMEye Proxy (monitors & forwards)
      ↓
Ollama API
```

1. Your application sends requests to LLMEye proxy
2. Proxy forwards requests to Ollama unchanged
3. Responses stream back through proxy to your app
4. Metrics collected in real-time from request/response
5. Dashboard updates automatically with aggregated statistics

**Overhead:** Minimal (<1ms typically) - the proxy is designed to be transparent

---

## 💡 Performance Tips

1. **Lower refresh rate for less overhead**: Use `--refresh-rate 2.0` or higher to reduce CPU usage
2. **Monitor network latency**: The proxy adds minimal overhead
3. **Historical data**: The tool stores the last 100 requests in memory
4. **Multiple models**: Track usage across different models simultaneously

---

## 🎯 Use Cases

- **Development**: Monitor performance during local development
- **Optimization**: Identify slow prompts or inefficient model usage
- **Comparison**: Compare different models' performance
- **Debugging**: Track errors and failed requests
- **Cost Estimation**: Track token usage for cost projections
- **Capacity Planning**: Understand your typical workload

---

## 🤝 Contributing

Issues and pull requests welcome! This tool is designed to be extensible.

**Potential enhancements:**
- Export metrics to CSV/JSON
- Grafana/Prometheus integration
- Support for other LLM backends (vLLM, LM Studio, LocalAI)
- Historical graphs and trends
- Cost estimation per model
- Memory usage tracking
- GPU utilization monitoring
- Web-based dashboard

---

## 📄 License

MIT License - feel free to modify and distribute

---

## 🆘 Getting Help

**Common Questions:**

<details>
<summary>Which mode should I use?</summary>

| Scenario | Recommended Mode |
|----------|------------------|
| First time user | **Simple Mode** |
| Single IDE/app | **Simple Mode** |
| Multiple applications | **Transparent Mode** (macOS) |
| Linux/Windows user | **Simple Mode** (only option) |
| Don't want to change configs | **Transparent Mode** (macOS) |
| Want simplest setup | **Simple Mode** |
</details>

<details>
<summary>Can I monitor remote Ollama instances?</summary>

Yes! Use `--ollama-host http://remote-host:11434` to point to a remote Ollama server.
</details>

<details>
<summary>Does this work with other LLM backends?</summary>

Currently only Ollama is supported, but the architecture is extensible. Support for vLLM, LM Studio, and other OpenAI-compatible backends could be added.
</details>

<details>
<summary>How do I export metrics?</summary>

Currently metrics are only displayed in the terminal. Export functionality (CSV/JSON) is a planned enhancement. The last 100 requests are kept in memory.
</details>

<details>
<summary>Will this slow down my requests?</summary>

No, the proxy adds minimal overhead (<1ms typically). All requests are forwarded immediately and responses stream in real-time.
</details>

---

**Need more help?**
- Check if services are running: `lsof -i :11434` and `lsof -i :11435`
- Review startup script help: `./start_llmeye.sh --help`
- File an issue on GitHub with your setup details
