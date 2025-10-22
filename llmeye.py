#!/usr/bin/env python3
"""
LLMEye - Local LLM Performance Monitoring Tool
Monitors Ollama API requests and tracks comprehensive performance metrics
"""

import asyncio
import time
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from collections import deque
import argparse

import aiohttp
from aiohttp import web
from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.layout import Layout
from rich.panel import Panel
from rich.text import Text
from rich import box

console = Console()


@dataclass
class RequestMetrics:
    """Metrics for a single request"""
    request_id: str
    timestamp: datetime
    model: str
    prompt_tokens: int
    response_tokens: int
    total_tokens: int
    inference_time: float
    tokens_per_second: float
    prompt_processing_time: float
    generation_time: float
    first_token_latency: Optional[float]
    error: Optional[str] = None
    temperature: Optional[float] = None
    context_length: Optional[int] = None


@dataclass
class SessionStats:
    """Aggregated statistics for the monitoring session"""
    session_start: datetime = field(default_factory=datetime.now)
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_tokens: int = 0
    total_inference_time: float = 0.0
    model_loading_times: Dict[str, float] = field(default_factory=dict)
    requests_by_model: Dict[str, int] = field(default_factory=dict)
    recent_requests: deque = field(default_factory=lambda: deque(maxlen=100))

    @property
    def session_duration(self) -> timedelta:
        return datetime.now() - self.session_start

    @property
    def error_rate(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return (self.failed_requests / self.total_requests) * 100

    @property
    def avg_tokens_per_second(self) -> float:
        if self.total_inference_time == 0:
            return 0.0
        return self.total_tokens / self.total_inference_time

    @property
    def avg_inference_time(self) -> float:
        if self.successful_requests == 0:
            return 0.0
        return self.total_inference_time / self.successful_requests


class MetricsCollector:
    """Collects and aggregates metrics from Ollama API requests"""

    def __init__(self):
        self.stats = SessionStats()
        self.current_requests: Dict[str, Dict[str, Any]] = {}

    def start_request(self, request_id: str, model: str, prompt: str, context_length: int = 0, temperature: float = None):
        """Track the start of a new request"""
        self.current_requests[request_id] = {
            'model': model,
            'prompt': prompt,
            'context_length': context_length,
            'temperature': temperature,
            'start_time': time.time(),
            'first_token_time': None,
            'tokens_received': 0,
        }

    def record_token(self, request_id: str, token: str):
        """Record a token received during streaming"""
        if request_id in self.current_requests:
            req = self.current_requests[request_id]
            if req['first_token_time'] is None:
                req['first_token_time'] = time.time()
            req['tokens_received'] += 1

    def complete_request(self, request_id: str, prompt_tokens: int, response_tokens: int,
                        prompt_eval_duration: float = 0, eval_duration: float = 0, error: str = None):
        """Mark a request as complete and calculate metrics"""
        if request_id not in self.current_requests:
            return

        req = self.current_requests[request_id]
        end_time = time.time()
        total_time = end_time - req['start_time']

        # Convert nanoseconds to seconds if needed
        prompt_processing_time = prompt_eval_duration / 1e9 if prompt_eval_duration > 1000 else prompt_eval_duration
        generation_time = eval_duration / 1e9 if eval_duration > 1000 else eval_duration

        first_token_latency = None
        if req['first_token_time']:
            first_token_latency = req['first_token_time'] - req['start_time']

        total_tokens = prompt_tokens + response_tokens
        tokens_per_second = response_tokens / generation_time if generation_time > 0 else 0

        metrics = RequestMetrics(
            request_id=request_id,
            timestamp=datetime.now(),
            model=req['model'],
            prompt_tokens=prompt_tokens,
            response_tokens=response_tokens,
            total_tokens=total_tokens,
            inference_time=total_time,
            tokens_per_second=tokens_per_second,
            prompt_processing_time=prompt_processing_time,
            generation_time=generation_time,
            first_token_latency=first_token_latency,
            temperature=req['temperature'],
            context_length=req['context_length'],
            error=error
        )

        # Update session stats
        self.stats.total_requests += 1
        if error:
            self.stats.failed_requests += 1
        else:
            self.stats.successful_requests += 1
            self.stats.total_input_tokens += prompt_tokens
            self.stats.total_output_tokens += response_tokens
            self.stats.total_tokens += total_tokens
            self.stats.total_inference_time += total_time

        model_name = req['model']
        self.stats.requests_by_model[model_name] = self.stats.requests_by_model.get(model_name, 0) + 1
        self.stats.recent_requests.append(metrics)

        del self.current_requests[request_id]

    def get_recent_metrics(self, limit: int = 10) -> List[RequestMetrics]:
        """Get the most recent request metrics"""
        return list(self.stats.recent_requests)[-limit:]


class OllamaProxy:
    """Proxy server that intercepts Ollama API requests"""

    def __init__(self, ollama_host: str = "http://localhost:11434", proxy_port: int = 11435):
        self.ollama_host = ollama_host.rstrip('/')
        self.proxy_port = proxy_port
        self.metrics = MetricsCollector()
        self.app = web.Application()
        self._setup_routes()

    def _setup_routes(self):
        """Setup proxy routes"""
        # Ollama native endpoints
        self.app.router.add_post('/api/generate', self.handle_generate)
        self.app.router.add_post('/api/chat', self.handle_chat)

        # OpenAI-compatible endpoints (multiple variations for compatibility)
        self.app.router.add_post('/v1/chat/completions', self.handle_openai_chat)
        self.app.router.add_post('/chat/completions', self.handle_openai_chat)  # Without /v1 prefix
        self.app.router.add_post('/v1/completions', self.handle_openai_completion)
        self.app.router.add_post('/completions', self.handle_openai_completion)  # Without /v1 prefix

        # Ollama API tags endpoint (for model listing)
        self.app.router.add_get('/api/tags', self.handle_tags)

        # Passthrough for everything else
        self.app.router.add_route('*', '/{path:.*}', self.handle_passthrough)

    async def handle_generate(self, request: web.Request) -> web.StreamResponse:
        """Handle /api/generate requests with metrics collection"""
        console.print(f"[cyan]→ /api/generate request received[/cyan]")
        try:
            body = await request.json()
            request_id = f"gen_{time.time()}"

            model = body.get('model', 'unknown')
            prompt = body.get('prompt', '')
            temperature = body.get('options', {}).get('temperature')
            context = body.get('context', [])
            context_length = len(context)

            self.metrics.start_request(request_id, model, prompt, context_length, temperature)

            # Forward request to Ollama
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.ollama_host}/api/generate",
                    json=body,
                    headers={'Content-Type': 'application/json'}
                ) as resp:

                    response = web.StreamResponse()
                    response.headers['Content-Type'] = 'application/json'
                    await response.prepare(request)

                    prompt_tokens = 0
                    response_tokens = 0
                    prompt_eval_duration = 0
                    eval_duration = 0

                    async for line in resp.content:
                        if line:
                            await response.write(line)

                            try:
                                data = json.loads(line)
                                if 'response' in data:
                                    self.metrics.record_token(request_id, data['response'])

                                if data.get('done', False):
                                    prompt_tokens = data.get('prompt_eval_count', 0)
                                    response_tokens = data.get('eval_count', 0)
                                    prompt_eval_duration = data.get('prompt_eval_duration', 0)
                                    eval_duration = data.get('eval_duration', 0)
                            except json.JSONDecodeError:
                                pass

                    self.metrics.complete_request(
                        request_id, prompt_tokens, response_tokens,
                        prompt_eval_duration, eval_duration
                    )

                    await response.write_eof()
                    return response

        except Exception as e:
            if 'request_id' in locals():
                self.metrics.complete_request(request_id, 0, 0, error=str(e))
            raise

    async def handle_chat(self, request: web.Request) -> web.StreamResponse:
        """Handle /api/chat requests with metrics collection"""
        console.print(f"[cyan]→ /api/chat request received[/cyan]")
        try:
            body = await request.json()
            request_id = f"chat_{time.time()}"

            model = body.get('model', 'unknown')
            messages = body.get('messages', [])
            prompt = json.dumps(messages)
            temperature = body.get('options', {}).get('temperature')

            self.metrics.start_request(request_id, model, prompt, len(messages), temperature)

            # Forward request to Ollama
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.ollama_host}/api/chat",
                    json=body,
                    headers={'Content-Type': 'application/json'}
                ) as resp:

                    response = web.StreamResponse()
                    response.headers['Content-Type'] = 'application/json'
                    await response.prepare(request)

                    prompt_tokens = 0
                    response_tokens = 0
                    prompt_eval_duration = 0
                    eval_duration = 0

                    async for line in resp.content:
                        if line:
                            await response.write(line)

                            try:
                                data = json.loads(line)
                                if 'message' in data and 'content' in data['message']:
                                    self.metrics.record_token(request_id, data['message']['content'])

                                if data.get('done', False):
                                    prompt_tokens = data.get('prompt_eval_count', 0)
                                    response_tokens = data.get('eval_count', 0)
                                    prompt_eval_duration = data.get('prompt_eval_duration', 0)
                                    eval_duration = data.get('eval_duration', 0)
                            except json.JSONDecodeError:
                                pass

                    self.metrics.complete_request(
                        request_id, prompt_tokens, response_tokens,
                        prompt_eval_duration, eval_duration
                    )

                    await response.write_eof()
                    return response

        except Exception as e:
            if 'request_id' in locals():
                self.metrics.complete_request(request_id, 0, 0, error=str(e))
            raise

    async def handle_openai_chat(self, request: web.Request) -> web.StreamResponse:
        """Handle OpenAI-compatible /v1/chat/completions requests"""
        console.print(f"[cyan]→ /v1/chat/completions request received[/cyan]")
        try:
            body = await request.json()
            request_id = f"openai_chat_{time.time()}"

            model = body.get('model', 'unknown').strip()  # Remove whitespace
            messages = body.get('messages', [])
            temperature = body.get('temperature')
            stream = body.get('stream', True)  # Default to streaming

            console.print(f"[dim]  Model: '{model}', Stream: {stream}, Messages: {len(messages)}[/dim]")

            # Normalize messages - ensure content is always a string
            normalized_messages = []
            for msg in messages:
                normalized_msg = {'role': msg.get('role', 'user')}
                content = msg.get('content', '')

                # If content is an array (multimodal format), extract text
                if isinstance(content, list):
                    text_parts = [part.get('text', '') for part in content if isinstance(part, dict) and 'text' in part]
                    normalized_msg['content'] = ''.join(text_parts)
                else:
                    normalized_msg['content'] = str(content)

                normalized_messages.append(normalized_msg)

            # Convert to Ollama format
            ollama_body = {
                'model': model,
                'messages': normalized_messages,
                'stream': stream,
                'options': {}
            }
            if temperature is not None:
                ollama_body['options']['temperature'] = temperature

            self.metrics.start_request(request_id, model, json.dumps(normalized_messages), len(normalized_messages), temperature)

            console.print(f"[dim]  Forwarding to Ollama: model='{model}', messages={len(normalized_messages)}[/dim]")

            # Forward to Ollama
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.ollama_host}/api/chat",
                    json=ollama_body,
                    headers={'Content-Type': 'application/json'}
                ) as resp:

                    response = web.StreamResponse()
                    response.headers['Content-Type'] = 'application/json' if not stream else 'text/event-stream'
                    await response.prepare(request)

                    prompt_tokens = 0
                    response_tokens = 0
                    prompt_eval_duration = 0
                    eval_duration = 0
                    collected_content = []

                    # Ollama always streams, we collect and convert
                    full_content = []
                    async for line in resp.content:
                        if line:
                            try:
                                data = json.loads(line)
                                console.print(f"[dim]  Ollama response chunk: {str(data)[:100]}...[/dim]")

                                if 'message' in data and 'content' in data['message']:
                                    content = data['message']['content']
                                    self.metrics.record_token(request_id, content)
                                    full_content.append(content)

                                    if stream:
                                        # Stream OpenAI-formatted responses
                                        openai_chunk = {
                                            'id': request_id,
                                            'object': 'chat.completion.chunk',
                                            'created': int(time.time()),
                                            'model': model,
                                            'choices': [{
                                                'index': 0,
                                                'delta': {'content': content},
                                                'finish_reason': None
                                            }]
                                        }
                                        await response.write(f"data: {json.dumps(openai_chunk)}\n\n".encode())

                                if data.get('done', False):
                                    prompt_tokens = data.get('prompt_eval_count', 0)
                                    response_tokens = data.get('eval_count', 0)
                                    prompt_eval_duration = data.get('prompt_eval_duration', 0)
                                    eval_duration = data.get('eval_duration', 0)

                                    if stream:
                                        # Send final chunk for streaming
                                        final_chunk = {
                                            'id': request_id,
                                            'object': 'chat.completion.chunk',
                                            'created': int(time.time()),
                                            'model': model,
                                            'choices': [{
                                                'index': 0,
                                                'delta': {},
                                                'finish_reason': 'stop'
                                            }]
                                        }
                                        await response.write(f"data: {json.dumps(final_chunk)}\n\n".encode())
                                        await response.write(b"data: [DONE]\n\n")
                                    else:
                                        # Send complete response for non-streaming
                                        complete_content = ''.join(full_content)
                                        openai_response = {
                                            'id': request_id,
                                            'object': 'chat.completion',
                                            'created': int(time.time()),
                                            'model': model,
                                            'choices': [{
                                                'index': 0,
                                                'message': {
                                                    'role': 'assistant',
                                                    'content': complete_content
                                                },
                                                'finish_reason': 'stop'
                                            }],
                                            'usage': {
                                                'prompt_tokens': prompt_tokens,
                                                'completion_tokens': response_tokens,
                                                'total_tokens': prompt_tokens + response_tokens
                                            }
                                        }
                                        await response.write(json.dumps(openai_response).encode())

                            except json.JSONDecodeError as e:
                                console.print(f"[red]JSON decode error: {e}[/red]")
                                pass

                    self.metrics.complete_request(
                        request_id, prompt_tokens, response_tokens,
                        prompt_eval_duration, eval_duration
                    )

                    console.print(f"[green]✓ OpenAI chat completed ({response_tokens} tokens)[/green]")

                    await response.write_eof()
                    return response

        except Exception as e:
            console.print(f"[red]✗ OpenAI chat error: {str(e)}[/red]")
            if 'request_id' in locals():
                self.metrics.complete_request(request_id, 0, 0, error=str(e))
            raise

    async def handle_openai_completion(self, request: web.Request) -> web.StreamResponse:
        """Handle OpenAI-compatible /v1/completions requests"""
        try:
            body = await request.json()
            request_id = f"openai_comp_{time.time()}"

            model = body.get('model', 'unknown')
            prompt = body.get('prompt', '')
            temperature = body.get('temperature')
            stream = body.get('stream', False)

            # Convert to Ollama format
            ollama_body = {
                'model': model,
                'prompt': prompt,
                'stream': stream,
                'options': {}
            }
            if temperature is not None:
                ollama_body['options']['temperature'] = temperature

            self.metrics.start_request(request_id, model, prompt, 0, temperature)

            # Forward to Ollama
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.ollama_host}/api/generate",
                    json=ollama_body,
                    headers={'Content-Type': 'application/json'}
                ) as resp:

                    response = web.StreamResponse()
                    response.headers['Content-Type'] = 'application/json' if not stream else 'text/event-stream'
                    await response.prepare(request)

                    prompt_tokens = 0
                    response_tokens = 0
                    prompt_eval_duration = 0
                    eval_duration = 0

                    if stream:
                        async for line in resp.content:
                            if line:
                                try:
                                    data = json.loads(line)

                                    if 'response' in data:
                                        content = data['response']
                                        self.metrics.record_token(request_id, content)

                                        # Convert to OpenAI format
                                        openai_chunk = {
                                            'id': request_id,
                                            'object': 'text_completion',
                                            'created': int(time.time()),
                                            'model': model,
                                            'choices': [{
                                                'text': content,
                                                'index': 0,
                                                'finish_reason': None
                                            }]
                                        }
                                        await response.write(f"data: {json.dumps(openai_chunk)}\n\n".encode())

                                    if data.get('done', False):
                                        prompt_tokens = data.get('prompt_eval_count', 0)
                                        response_tokens = data.get('eval_count', 0)
                                        prompt_eval_duration = data.get('prompt_eval_duration', 0)
                                        eval_duration = data.get('eval_duration', 0)

                                        final_chunk = {
                                            'id': request_id,
                                            'object': 'text_completion',
                                            'created': int(time.time()),
                                            'model': model,
                                            'choices': [{
                                                'text': '',
                                                'index': 0,
                                                'finish_reason': 'stop'
                                            }]
                                        }
                                        await response.write(f"data: {json.dumps(final_chunk)}\n\n".encode())
                                        await response.write(b"data: [DONE]\n\n")

                                except json.JSONDecodeError:
                                    pass
                    else:
                        full_response = await resp.read()
                        data = json.loads(full_response)

                        content = data.get('response', '')
                        prompt_tokens = data.get('prompt_eval_count', 0)
                        response_tokens = data.get('eval_count', 0)
                        prompt_eval_duration = data.get('prompt_eval_duration', 0)
                        eval_duration = data.get('eval_duration', 0)

                        openai_response = {
                            'id': request_id,
                            'object': 'text_completion',
                            'created': int(time.time()),
                            'model': model,
                            'choices': [{
                                'text': content,
                                'index': 0,
                                'finish_reason': 'stop'
                            }],
                            'usage': {
                                'prompt_tokens': prompt_tokens,
                                'completion_tokens': response_tokens,
                                'total_tokens': prompt_tokens + response_tokens
                            }
                        }
                        await response.write(json.dumps(openai_response).encode())

                    self.metrics.complete_request(
                        request_id, prompt_tokens, response_tokens,
                        prompt_eval_duration, eval_duration
                    )

                    await response.write_eof()
                    return response

        except Exception as e:
            if 'request_id' in locals():
                self.metrics.complete_request(request_id, 0, 0, error=str(e))
            raise

    async def handle_tags(self, request: web.Request) -> web.Response:
        """Handle /api/tags requests (list available models)"""
        console.print(f"[dim]→ /api/tags request (model list)[/dim]")
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(f"{self.ollama_host}/api/tags") as resp:
                    return web.Response(
                        status=resp.status,
                        body=await resp.read(),
                        headers={'Content-Type': 'application/json'}
                    )
            except Exception as e:
                console.print(f"[red]Error fetching tags: {str(e)}[/red]")
                return web.Response(
                    status=502,
                    text=f"Error: {str(e)}"
                )

    async def handle_passthrough(self, request: web.Request) -> web.Response:
        """Pass through other requests unchanged"""
        path = request.match_info.get('path', '')

        # Log the request for debugging
        console.print(f"[dim]Passthrough: {request.method} /{path}[/dim]")

        async with aiohttp.ClientSession() as session:
            url = f"{self.ollama_host}/{path}"

            try:
                async with session.request(
                    method=request.method,
                    url=url,
                    headers=request.headers,
                    data=await request.read()
                ) as resp:
                    return web.Response(
                        status=resp.status,
                        body=await resp.read(),
                        headers=resp.headers
                    )
            except Exception as e:
                console.print(f"[red]Passthrough error for /{path}: {str(e)}[/red]")
                return web.Response(
                    status=502,
                    text=f"Proxy error: {str(e)}"
                )

    async def start(self):
        """Start the proxy server"""
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, 'localhost', self.proxy_port)
        await site.start()
        return runner


class Dashboard:
    """Real-time terminal dashboard for displaying metrics"""

    def __init__(self, metrics: MetricsCollector):
        self.metrics = metrics

    def create_performance_table(self) -> Table:
        """Create table showing recent performance metrics"""
        table = Table(title="Recent Requests", box=box.ROUNDED, show_header=True, header_style="bold magenta")

        table.add_column("Time", style="cyan", width=8)
        table.add_column("Model", style="green", width=20)
        table.add_column("Tokens", justify="right", style="yellow", width=10)
        table.add_column("TPS", justify="right", style="blue", width=8)
        table.add_column("Latency", justify="right", style="magenta", width=10)
        table.add_column("Status", justify="center", width=8)

        recent = self.metrics.get_recent_metrics(10)
        for req in reversed(recent):
            time_str = req.timestamp.strftime("%H:%M:%S")
            model_short = req.model.split(':')[0][:18]
            tokens = f"{req.total_tokens}"
            tps = f"{req.tokens_per_second:.1f}" if req.tokens_per_second else "N/A"
            latency = f"{req.inference_time:.2f}s"
            status = "[red]Error[/red]" if req.error else "[green]OK[/green]"

            table.add_row(time_str, model_short, tokens, tps, latency, status)

        if not recent:
            table.add_row("--", "--", "--", "--", "--", "--")

        return table

    def create_stats_panel(self) -> Panel:
        """Create panel with session statistics"""
        stats = self.metrics.stats

        duration = stats.session_duration
        duration_str = str(duration).split('.')[0]

        content = Text()
        content.append("SESSION STATISTICS\n", style="bold cyan")
        content.append("─" * 40 + "\n", style="dim")

        content.append(f"Duration: ", style="bold")
        content.append(f"{duration_str}\n", style="green")

        content.append(f"Total Requests: ", style="bold")
        content.append(f"{stats.total_requests}", style="yellow")
        content.append(f" ({stats.successful_requests} success, {stats.failed_requests} failed)\n", style="dim")

        content.append(f"Error Rate: ", style="bold")
        error_style = "red" if stats.error_rate > 5 else "green"
        content.append(f"{stats.error_rate:.1f}%\n", style=error_style)

        content.append(f"\nTotal Tokens: ", style="bold")
        content.append(f"{stats.total_tokens:,}\n", style="cyan")

        content.append(f"  Input: ", style="dim")
        content.append(f"{stats.total_input_tokens:,}\n", style="cyan")

        content.append(f"  Output: ", style="dim")
        content.append(f"{stats.total_output_tokens:,}\n", style="cyan")

        content.append(f"\nAvg Inference Time: ", style="bold")
        content.append(f"{stats.avg_inference_time:.2f}s\n", style="magenta")

        content.append(f"Avg Tokens/Second: ", style="bold")
        content.append(f"{stats.avg_tokens_per_second:.1f}\n", style="blue")

        if stats.requests_by_model:
            content.append(f"\nRequests by Model:\n", style="bold")
            for model, count in stats.requests_by_model.items():
                model_short = model.split(':')[0][:20]
                content.append(f"  {model_short}: ", style="dim")
                content.append(f"{count}\n", style="yellow")

        return Panel(content, border_style="blue", box=box.ROUNDED)

    def create_latency_panel(self) -> Panel:
        """Create panel showing latency breakdown"""
        recent = self.metrics.get_recent_metrics(10)

        if not recent:
            return Panel("No data yet", title="Latency Breakdown", border_style="yellow")

        # Calculate averages from recent requests
        valid_requests = [r for r in recent if not r.error]

        if not valid_requests:
            return Panel("No successful requests yet", title="Latency Breakdown", border_style="yellow")

        avg_prompt_time = sum(r.prompt_processing_time for r in valid_requests) / len(valid_requests)
        avg_gen_time = sum(r.generation_time for r in valid_requests) / len(valid_requests)
        avg_first_token = sum(r.first_token_latency for r in valid_requests if r.first_token_latency) / len([r for r in valid_requests if r.first_token_latency]) if any(r.first_token_latency for r in valid_requests) else 0

        content = Text()
        content.append("LATENCY BREAKDOWN (Avg)\n", style="bold cyan")
        content.append("─" * 30 + "\n", style="dim")

        content.append(f"Prompt Processing: ", style="bold")
        content.append(f"{avg_prompt_time:.3f}s\n", style="yellow")

        content.append(f"First Token: ", style="bold")
        content.append(f"{avg_first_token:.3f}s\n", style="magenta")

        content.append(f"Generation: ", style="bold")
        content.append(f"{avg_gen_time:.3f}s\n", style="green")

        return Panel(content, title="Latency Breakdown", border_style="yellow", box=box.ROUNDED)

    def create_layout(self) -> Layout:
        """Create the complete dashboard layout"""
        layout = Layout()

        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="top_row", ratio=1),
            Layout(name="bottom_row", ratio=2)
        )

        # Top row: Latency on left, Session Stats on right
        layout["top_row"].split_row(
            Layout(name="latency", ratio=1),
            Layout(name="stats", ratio=1)
        )

        # Bottom row: Recent Requests table (full width)

        # Header
        header = Panel(
            Text("LLMEye - Local LLM Performance Monitor", justify="center", style="bold white"),
            style="bold blue"
        )
        layout["header"].update(header)

        # Top row: Latency Breakdown (left) and Session Statistics (right)
        layout["latency"].update(self.create_latency_panel())
        layout["stats"].update(self.create_stats_panel())

        # Bottom row: Recent Requests table
        layout["bottom_row"].update(self.create_performance_table())

        return layout

    async def run(self, refresh_rate: float = 1.0):
        """Run the live dashboard"""
        with Live(self.create_layout(), refresh_per_second=1/refresh_rate, console=console) as live:
            while True:
                await asyncio.sleep(refresh_rate)
                live.update(self.create_layout())


async def main():
    parser = argparse.ArgumentParser(description="LLMEye - Monitor local LLM performance")
    parser.add_argument(
        "--ollama-host",
        default="http://localhost:11434",
        help="Ollama API host (default: http://localhost:11434)"
    )
    parser.add_argument(
        "--proxy-port",
        type=int,
        default=11435,
        help="Port for the proxy server (default: 11435)"
    )
    parser.add_argument(
        "--refresh-rate",
        type=float,
        default=1.0,
        help="Dashboard refresh rate in seconds (default: 1.0)"
    )

    args = parser.parse_args()

    console.print("\n[bold cyan]LLMEye - Local LLM Performance Monitor[/bold cyan]")
    console.print(f"[dim]Starting proxy on port {args.proxy_port}...[/dim]\n")

    proxy = OllamaProxy(ollama_host=args.ollama_host, proxy_port=args.proxy_port)
    dashboard = Dashboard(proxy.metrics)

    # Start proxy server
    await proxy.start()

    console.print(f"[green]✓[/green] Proxy server running on http://localhost:{args.proxy_port}")
    console.print(f"[yellow]→[/yellow] Point your Ollama client to http://localhost:{args.proxy_port}")
    console.print(f"[dim]Press Ctrl+C to stop[/dim]\n")

    await asyncio.sleep(2)

    # Start dashboard
    try:
        await dashboard.run(refresh_rate=args.refresh_rate)
    except KeyboardInterrupt:
        console.print("\n[yellow]Shutting down...[/yellow]")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
