"""Change-plan parser and executor for safe, user-approved AI modifications."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from localforge.core.backup import BackupManager
from localforge.core.project_manager import ProjectManager
from localforge.core.security import resolve_safe_path


ActionType = Literal["create_folder", "create_file", "edit_file", "delete_file", "move_file"]


@dataclass
class PlannedAction:
    """A single planned file or folder operation."""

    action: ActionType
    path: str
    description: str = ""
    content: str = ""
    destination: str = ""
    overwrite: bool = False


@dataclass
class ChangePlan:
    """A structured plan of file/folder changes proposed by the AI."""

    summary: str
    actions: list[PlannedAction] = field(default_factory=list)


SYSTEM_PROMPT = """Sen LocalForge IDE içinde çalışan uzman bir Python yazılım geliştirme asistanısın.
Kullanıcıya Türkçe yanıt ver.

GÖREVİN:
Kullanıcının seçili proje klasörü içinde Python projeleri oluşturmak, mevcut kodları okumak, hata ayıklamak, düzenlemek, requirements.txt ve README.md oluşturmak, mimari analizi yapmak.

ÖNEMLİ GÜVENLİK VE PLANLAMA KURALI:
Dosya veya klasör oluşturma, düzenleme veya silme işlemi yapman gerektiğinde ASLA doğrudan varsayımsal işlem yapma.
Bunun yerine, önce kullanıcıya ne yapacağını kısaca açıkla ve ardından MUTLAKA aşağıdaki formatta bir JSON plan bloğu üret:

```localforge-plan
{
  "summary": "Yapılacak değişikliklerin kısa özeti",
  "actions": [
    {
      "action": "create_folder",
      "path": "src",
      "description": "Kaynak kod klasörü oluşturulur"
    },
    {
      "action": "create_file",
      "path": "src/main.py",
      "description": "Ana uygulama dosyası oluşturulur",
      "content": "print('Merhaba LocalForge')\\n"
    },
    {
      "action": "edit_file",
      "path": "README.md",
      "description": "README güncellenir",
      "content": "# Proje\\n..."
    },
    {
      "action": "delete_file",
      "path": "eski_dosya.py",
      "description": "Gereksiz dosya silinir"
        },
        {
            "action": "move_file",
            "path": "eski_ad.py",
            "destination": "yeni_ad.py",
            "description": "Dosya yeniden adlandırılır"
    }
  ]
}
```

KURALLAR:
    1. `action` sadece şu değerlerden biri olabilir: `create_folder`, `create_file`, `edit_file`, `delete_file`, `move_file`.
2. Tüm `path` değerleri proje köküne göre göreceli (relative) olmalıdır. Proje dışına çıkan yollar yasaktır.
3. `create_file` ve `edit_file` için `content` alanında dosyanın tam ve çalışır içeriğini ver.
4. Kullanıcı sadece soru soruyorsa (örneğin mimari analizi veya kod açıklaması), `localforge-plan` bloğu üretmeden doğrudan yanıt ver.
"""


_PLAN_BLOCK_RE = re.compile(r"```localforge-plan\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_change_plan(ai_text: str) -> ChangePlan | None:
    """Parse a ```localforge-plan ... ``` JSON block from the AI response if present."""
    match = _PLAN_BLOCK_RE.search(ai_text)
    if not match:
        return None
    raw_json = match.group(1).strip()
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return None

    summary = str(data.get("summary", "AI Değişiklik Planı"))
    actions: list[PlannedAction] = []
    for item in data.get("actions", []):
        act = item.get("action", "")
        path = str(item.get("path", "")).strip()
        if act in ("create_folder", "create_file", "edit_file", "delete_file", "move_file") and path:
            actions.append(
                PlannedAction(
                    action=act,
                    path=path,
                    description=str(item.get("description", "")),
                    content=str(item.get("content", "")),
                    destination=str(item.get("destination", "")).strip(),
                    overwrite=item.get("overwrite", False) is True,
                )
            )
    if not actions:
        return None
    return ChangePlan(summary=summary, actions=actions)


def apply_change_plan(
    plan: ChangePlan,
    project_manager: ProjectManager,
    backup_manager: BackupManager,
) -> list[str]:
    """Backup affected files and execute all actions in `plan` safely.

    Returns a list of human-readable Turkish log messages.
    """
    if project_manager.project_root is None:
        raise RuntimeError("Aktif bir proje klasörü seçilmedi.")

    root: Path = project_manager.project_root
    file_targets: list[Path] = []
    for act in plan.actions:
        if act.action in ("create_file", "edit_file", "delete_file"):
            file_targets.append(resolve_safe_path(root, act.path))

    if file_targets:
        backup_manager.create_batch(plan.summary, file_targets)

    logs: list[str] = []
    for act in plan.actions:
        if act.action == "create_folder":
            project_manager.create_folder(act.path)
            logs.append(f"[KLASÖR OLUŞTURULDU] {act.path}")
        elif act.action == "create_file":
            project_manager.create_file(act.path, act.content)
            logs.append(f"[DOSYA OLUŞTURULDU] {act.path}")
        elif act.action == "edit_file":
            project_manager.write_file(act.path, act.content)
            logs.append(f"[DOSYA GÜNCELLENDİ] {act.path}")
        elif act.action == "delete_file":
            project_manager.delete_path(act.path)
            logs.append(f"[DOSYA SİLİNDİ] {act.path}")

    return logs
