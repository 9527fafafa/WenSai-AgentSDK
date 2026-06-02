from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from app.bridges.event_bridge.emitter import EventEmitter
from app.config import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MAX_FILE_CHARS,
    DEEPSEEK_MAX_INPUT_CHARS,
    DEEPSEEK_MODEL,
    DEEPSEEK_TIMEOUT_SECONDS,
)
from app.runs.context import AgentContext
from app.runs.schemas import RuntimeResult
from app.runtimes.base import AgentRuntime


class DeepSeekRuntime(AgentRuntime):
    async def run(self, context: AgentContext) -> RuntimeResult:
        if not DEEPSEEK_API_KEY:
            raise RuntimeError("DEEPSEEK_API_KEY is not configured")

        model = selected_model(context)
        emitter = EventEmitter(context)
        await emitter.emit("agent_runtime_started", "DeepSeek runtime started", {"runtime": "deepseek", "model": model})

        input_summary = collect_input_files(context.workspace_dir / "input")
        prompt = build_prompt(context, input_summary)
        await emitter.thinking(
            "Sending task to DeepSeek",
            {
                "runtime": "deepseek",
                "model": model,
                "input_files": input_summary["files"],
                "truncated": input_summary["truncated"],
            },
        )

        data = await call_deepseek(prompt, model)
        output_text = extract_output_text(data)
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
        await emitter.message(output_text, {"runtime": "deepseek", "model": model, "usage": usage})
        await emitter.emit("agent_runtime_stopped", "DeepSeek runtime finished", {"runtime": "deepseek", "usage": usage})

        return RuntimeResult(
            output_text=output_text,
            metadata={
                "runtime": "deepseek",
                "model": model,
                "usage": usage,
                "inputFiles": input_summary["files"],
                "truncatedInput": input_summary["truncated"],
            },
        )


async def call_deepseek(prompt: str, model: str) -> dict[str, Any]:
    url = f"{DEEPSEEK_BASE_URL.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are WenSai's document and business-analysis agent. "
                    "Answer in Chinese by default. Be concrete, structured, and cite attached file sections when useful."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=DEEPSEEK_TIMEOUT_SECONDS) as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()


def selected_model(context: AgentContext) -> str:
    requested = (context.task.model or "").strip().lower()
    if requested in {"", "default", "deepseek-v4", "deepseek", "deepseek-chat", "deepseek_v4"}:
        return DEEPSEEK_MODEL
    return context.task.model or DEEPSEEK_MODEL


def extract_output_text(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content.strip()
    raise RuntimeError("DeepSeek returned an empty response")


def build_prompt(context: AgentContext, input_summary: dict[str, Any]) -> str:
    sections = [
        "Task objective:",
        context.task.prompt.strip(),
        "",
        f"Task ID: {context.task.id}",
        f"Requested model: {context.task.model}",
    ]
    if input_summary["text"].strip():
        sections.extend(["", "Attached file content:", input_summary["text"]])
    else:
        sections.extend(
            [
                "",
                (
                    "No readable attachment text was found. If the user asks for file analysis, "
                    "explain that a text-extractable PDF or text file is needed."
                ),
            ]
        )
    return "\n".join(sections).strip()


def collect_input_files(input_dir: Path) -> dict[str, Any]:
    if not input_dir.exists():
        return {"text": "", "files": [], "truncated": False}

    chunks: list[str] = []
    files: list[str] = []
    total_chars = 0
    truncated = False

    for path in sorted(item for item in input_dir.rglob("*") if item.is_file()):
        rel = path.relative_to(input_dir).as_posix()
        text = read_supported_file(path)
        if not text.strip():
            continue
        files.append(rel)
        text = normalize_text(text)
        if len(text) > DEEPSEEK_MAX_FILE_CHARS:
            text = text[:DEEPSEEK_MAX_FILE_CHARS] + "\n[File content truncated]"
            truncated = True
        block = f"\n--- File: input/{rel} ---\n{text}\n"
        remaining = DEEPSEEK_MAX_INPUT_CHARS - total_chars
        if remaining <= 0:
            truncated = True
            break
        if len(block) > remaining:
            block = block[:remaining] + "\n[Attachment content truncated]\n"
            truncated = True
        chunks.append(block)
        total_chars += len(block)

    return {"text": "\n".join(chunks).strip(), "files": files, "truncated": truncated}


def read_supported_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return read_pdf_text(path)
    if suffix in {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".log"}:
        return path.read_text(encoding="utf-8", errors="replace")
    return ""


def read_pdf_text(path: Path) -> str:
    try:
        import pypdf

        reader = pypdf.PdfReader(str(path))
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                pages.append(f"[Page {index}]\n{text.strip()}")
        return "\n\n".join(pages)
    except Exception as exc:
        return f"[PDF text extraction failed: {exc}]"


def normalize_text(value: str) -> str:
    return "\n".join(line.rstrip() for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()
