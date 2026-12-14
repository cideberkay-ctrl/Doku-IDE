"""CustomThinker: Model-independent thinking and task planning layer for LocalForge IDE."""

from __future__ import annotations

import ast
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from localforge.core.project_manager import IGNORED_DIRS, ProjectManager


@dataclass
class ThinkingReport:
    """Structured analysis produced by CustomThinker before AI code generation."""

    intent: str  # "create_project", "edit_code", "debug", "question"
    steps: list[str] = field(default_factory=list)
    candidate_files: list[str] = field(default_factory=list)
    planning_prompt_addon: str = ""


class ThinkingStrategy(ABC):
    """Base class for extensible thinking strategies."""

    name: str = "base"

    @abstractmethod
    def analyze(
        self,
        user_request: str,
        project_manager: ProjectManager,
        active_file: Path | None = None,
    ) -> ThinkingReport:
        """Analyze user request and project state to produce a ThinkingReport."""


class StructuredStepStrategy(ThinkingStrategy):
    """Default strategy: classifies intent, scans project files, and builds step-by-step guidance."""

    name = "structured_step"

    def analyze(
        self,
        user_request: str,
        project_manager: ProjectManager,
        active_file: Path | None = None,
    ) -> ThinkingReport:
        req = user_request.lower()
        if any(k in req for k in ("hata", "bug", "error", "traceback", "düzelt", "fix")):
            intent = "debug"
        elif any(k in req for k in ("oluştur", "yeni proje", "sıfırdan", "create", "başlat")):
            intent = "create_project"
        elif any(k in req for k in ("düzenle", "ekle", "güncelle", "refactor", "değiştir", "yaz")):
            intent = "edit_code"
        else:
            intent = "question"

        candidate_files: list[str] = []
        root = project_manager.project_root
        if root and root.exists():
            for p in sorted(root.rglob("*.py")):
                if any(part in IGNORED_DIRS for part in p.parts):
                    continue
                rel = str(p.relative_to(root)).replace("\\", "/")
                if p.name.lower() in req or (active_file and p.resolve() == active_file.resolve()):
                    candidate_files.append(rel)
                if len(candidate_files) >= 10:
                    break

        steps = self._build_steps(intent, candidate_files)
        addon = (
            "\n\n[CustomThinker Planlama Katmanı]\n"
            f"- Algılanan Görev Türü: {intent}\n"
            f"- Öncelikli Adımlar:\n  " + "\n  ".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
        )
        if candidate_files:
            addon += f"\n- İlgili Proje Dosyaları: {', '.join(candidate_files)}"
        addon += "\n- Not: Kod değişikliği gerekiyorsa önce `localforge-plan` bloğu üret."

        return ThinkingReport(
            intent=intent,
            steps=steps,
            candidate_files=candidate_files,
            planning_prompt_addon=addon,
        )

    def _build_steps(self, intent: str, candidates: list[str]) -> list[str]:
        if intent == "create_project":
            return [
                "Proje klasör yapısını ve modülleri tasarla.",
                "Gerekli bağımlılıkları (requirements.txt) ve README.md'yi belirle.",
                "Çalışır Python dosyalarını `localforge-plan` ile öner.",
            ]
        if intent == "debug":
            return [
                "Hata mesajını ve ilgili dosyaları incele.",
                "Kök nedeni belirle ve kullanıcıya açıkla.",
                "Düzeltmeyi `localforge-plan` ile öner.",
            ]
        if intent == "edit_code":
            target_info = f" ({', '.join(candidates)})" if candidates else ""
            return [
                f"Mevcut kod yapısını incele{target_info}.",
                "Değişikliklerin yan etkilerini kontrol et.",
                "Düzenlemeleri `localforge-plan` ile öner.",
            ]
        return [
            "Proje yapısını ve soruyu analiz et.",
            "Net ve doğru Türkçe açıklama sun.",
        ]


class CustomThinker:
    """Model-independent task planner and output validator."""

    def __init__(self, strategy: ThinkingStrategy | None = None) -> None:
        self.strategy: ThinkingStrategy = strategy or StructuredStepStrategy()

    def set_strategy(self, strategy: ThinkingStrategy) -> None:
        self.strategy = strategy

    def plan(
        self,
        user_request: str,
        project_manager: ProjectManager,
        active_file: Path | None = None,
    ) -> ThinkingReport:
        return self.strategy.analyze(user_request, project_manager, active_file)

    def validate_python_blocks(self, ai_response: str) -> list[str]:
        """Check ```python ... ``` code blocks in AI output for syntax errors."""
        errors: list[str] = []
        blocks = re.findall(r"```python\s*\n(.*?)```", ai_response, re.DOTALL | re.IGNORECASE)
        for idx, code in enumerate(blocks, 1):
            try:
                ast.parse(code)
            except SyntaxError as exc:
                errors.append(f"Python bloğu #{idx} sözdizimi hatası (satır {exc.lineno}): {exc.msg}")
        return errors
