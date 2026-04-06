"""
Executor de cadência proativa — Hepia.

Verifica médicos com touchpoint devido e dispara as mensagens
conforme a cadência definida na campanha.

Regras:
  - Só envia para médicos com consent_status = 'consented'
  - Só envia entre 8h-19h BRT em dias úteis
  - Máximo 1 mensagem proativa por médico por dia
  - Atualiza doctor_cadence_progress após cada envio

Uso:
    python hepia/tools/execute_cadence.py [--dry-run] [--client-id UUID]

Variáveis necessárias no .env:
    SUPABASE_URL, SUPABASE_ANON_KEY
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT_DIR = Path(__file__).parent.parent.parent
load_dotenv(ROOT_DIR / ".env")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
ANON_KEY     = os.environ.get("SUPABASE_ANON_KEY", "")
SUPABASE_PROJECT_REF = SUPABASE_URL.split("//")[-1].split(".")[0] if SUPABASE_URL else ""

# BRT = UTC-3
BRT_OFFSET = timezone(timedelta(hours=-3))


def _headers():
    return {
        "Authorization": f"Bearer {ANON_KEY}",
        "apikey": ANON_KEY,
        "Content-Type": "application/json",
    }


def is_within_business_hours() -> bool:
    """Verifica se está dentro do horário 8h-19h BRT."""
    now_brt = datetime.now(BRT_OFFSET)
    return 8 <= now_brt.hour < 19


def is_weekday() -> bool:
    """Verifica se é dia útil (seg-sex)."""
    return datetime.now(BRT_OFFSET).weekday() < 5  # 0=seg, 4=sex


def next_business_day_8am() -> str:
    """Retorna o próximo dia útil às 8h BRT em ISO format."""
    now = datetime.now(BRT_OFFSET)
    next_day = now + timedelta(days=1)
    # Pular fim de semana
    while next_day.weekday() >= 5:
        next_day += timedelta(days=1)
    next_8am = next_day.replace(hour=8, minute=0, second=0, microsecond=0)
    return next_8am.isoformat()


def fetch_due_touchpoints(client_id: str | None = None) -> list:
    """
    Busca médicos com touchpoints vencidos e consentimento.
    """
    now_iso = datetime.now(timezone.utc).isoformat()

    url = (
        f"{SUPABASE_URL}/rest/v1/doctor_cadence_progress"
        f"?status=eq.active"
        f"&next_touchpoint_at=lte.{now_iso}"
        f"&select=id,doctor_id,cadence_id,campaign_id,current_touchpoint,"
        f"next_touchpoint_at,doctors(id,name,client_id,phone,consent_status,opted_out),"
        f"cadences(id,total_touchpoints,min_interval_days,allowed_days,"
        f"send_window_start,send_window_end,touchpoints(*))"
    )

    if client_id:
        url += f"&doctors.client_id=eq.{client_id}"

    r = requests.get(url, headers=_headers(), timeout=30)
    if not r.ok:
        print(f"[cadence] Erro ao buscar touchpoints: {r.status_code} {r.text}", file=sys.stderr)
        return []

    return r.json() or []


def fetch_touchpoint_details(cadence_id: str, touchpoint_number: int) -> dict | None:
    """Busca detalhes do touchpoint específico."""
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/touchpoints"
        f"?cadence_id=eq.{cadence_id}"
        f"&touchpoint_number=eq.{touchpoint_number}"
        f"&select=*&limit=1",
        headers=_headers(),
        timeout=15,
    )
    if not r.ok or not r.json():
        return None
    data = r.json()
    return data[0] if data else None


def has_sent_today(doctor_id: str, client_id: str) -> bool:
    """Verifica se já foi enviada mensagem proativa hoje para este médico."""
    today_start = datetime.now(BRT_OFFSET).replace(
        hour=0, minute=0, second=0, microsecond=0
    ).astimezone(timezone.utc).isoformat()

    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/messages"
        f"?doctor_id=eq.{doctor_id}"
        f"&client_id=eq.{client_id}"
        f"&direction=eq.outbound"
        f"&actor=eq.hepia"
        f"&sent_at=gte.{today_start}"
        f"&select=id&limit=1",
        headers=_headers(),
        timeout=15,
    )
    if not r.ok:
        return False
    return len(r.json() or []) > 0


def send_touchpoint_message(
    doctor_id: str,
    content: str,
    campaign_id: str,
    touchpoint_number: int,
    dry_run: bool = False,
) -> dict:
    """Envia mensagem do touchpoint via edge function whatsapp-send."""
    if dry_run:
        return {"ok": True, "dry_run": True, "message": content[:100] + "..."}

    edge_url = f"https://{SUPABASE_PROJECT_REF}.supabase.co/functions/v1/whatsapp-send"
    try:
        r = requests.post(
            edge_url,
            headers={
                "Authorization": f"Bearer {ANON_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "doctor_id": doctor_id,
                "content": content,
                "actor": "hepia",
                "campaign_id": campaign_id,
                "touchpoint_number": touchpoint_number,
                "enforce_hours": False,  # Horário já verificado aqui
            },
            timeout=30,
        )
        return {"ok": r.ok, "status": r.status_code, "body": r.json()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def update_cadence_progress(
    progress_id: str,
    next_touchpoint_number: int,
    total_touchpoints: int,
    min_interval_days: int,
    dry_run: bool = False,
) -> bool:
    """Atualiza o progresso do médico na cadência."""
    if dry_run:
        return True

    if next_touchpoint_number > total_touchpoints:
        # Cadência completa
        payload = {
            "status": "completed",
            "current_touchpoint": total_touchpoints,
            "completed_at": datetime.utcnow().isoformat(),
            "next_touchpoint_at": None,
        }
    else:
        next_date = (
            datetime.now(timezone.utc) + timedelta(days=min_interval_days)
        ).isoformat()
        payload = {
            "current_touchpoint": next_touchpoint_number - 1,
            "next_touchpoint_at": next_date,
        }

    r = requests.patch(
        f"{SUPABASE_URL}/rest/v1/doctor_cadence_progress?id=eq.{progress_id}",
        headers=_headers(),
        json=payload,
        timeout=15,
    )
    return r.status_code in (200, 204)


def log_agent_run(client_id: str, status: str, details: dict) -> None:
    """Registra execução em agent_runs."""
    requests.post(
        f"{SUPABASE_URL}/rest/v1/agent_runs",
        headers={**_headers(), "Prefer": "return=minimal"},
        json={
            "client_id": client_id,
            "agent_name": "hepia",
            "action": "execute_cadence",
            "status": status,
            "details": details,
            "started_at": datetime.utcnow().isoformat(),
            "completed_at": datetime.utcnow().isoformat(),
        },
        timeout=15,
    )


def run_cadence(client_id: str | None = None, dry_run: bool = False) -> dict:
    """
    Entry point: executa todos os touchpoints vencidos.
    """
    summary = {
        "checked": 0,
        "sent": 0,
        "skipped": [],
        "errors": [],
        "dry_run": dry_run,
    }

    # Verificar horário e dia
    if not is_within_business_hours():
        summary["skipped"].append({
            "reason": "outside_business_hours",
            "next_attempt": next_business_day_8am(),
        })
        print("[cadence] Fora do horário comercial (8h-19h BRT). Abortando.")
        return summary

    if not is_weekday():
        summary["skipped"].append({
            "reason": "weekend",
            "next_attempt": next_business_day_8am(),
        })
        print("[cadence] Fim de semana — sem envios proativos.")
        return summary

    due = fetch_due_touchpoints(client_id)
    summary["checked"] = len(due)

    for progress in due:
        doctor = progress.get("doctors") or {}
        cadence = progress.get("cadences") or {}
        doctor_id = progress.get("doctor_id")
        doctor_client_id = doctor.get("client_id")

        if not doctor_id or not doctor_client_id:
            continue

        skip_reason = None

        # Verificar consent
        if doctor.get("consent_status") != "consented":
            skip_reason = f"doctor {doctor_id}: consent_status={doctor.get('consent_status')}"
        # Verificar opt-out
        elif doctor.get("opted_out"):
            skip_reason = f"doctor {doctor_id}: opted_out=true"
        # Verificar limite diário
        elif has_sent_today(doctor_id, doctor_client_id):
            skip_reason = f"doctor {doctor_id}: já recebeu mensagem proativa hoje"

        if skip_reason:
            summary["skipped"].append({"reason": skip_reason})
            continue

        # Determinar próximo touchpoint
        current_tp = progress.get("current_touchpoint", 0)
        next_tp_number = current_tp + 1
        total_tps = cadence.get("total_touchpoints", 5)

        if next_tp_number > total_tps:
            # Marcar como completo
            update_cadence_progress(
                progress["id"], next_tp_number, total_tps,
                cadence.get("min_interval_days", 2), dry_run
            )
            summary["skipped"].append({
                "reason": f"doctor {doctor_id}: cadência completa ({total_tps} TPs)"
            })
            continue

        # Buscar conteúdo do touchpoint
        tp_details = fetch_touchpoint_details(cadence.get("id", ""), next_tp_number)
        message_content = None

        if tp_details:
            message_content = tp_details.get("opening_message")

        if not message_content:
            summary["errors"].append({
                "doctor_id": doctor_id,
                "error": f"Touchpoint {next_tp_number} sem conteúdo definido",
            })
            continue

        # Enviar
        send_result = send_touchpoint_message(
            doctor_id=doctor_id,
            content=message_content,
            campaign_id=progress.get("campaign_id", ""),
            touchpoint_number=next_tp_number,
            dry_run=dry_run,
        )

        if send_result.get("ok"):
            # Atualizar progresso
            update_cadence_progress(
                progress["id"],
                next_tp_number + 1,
                total_tps,
                cadence.get("min_interval_days", 2),
                dry_run,
            )
            summary["sent"] += 1
            print(
                f"[cadence] {'[DRY-RUN] ' if dry_run else ''}TP{next_tp_number} enviado → "
                f"Dr(a). {doctor.get('name', doctor_id)}"
            )
        else:
            summary["errors"].append({
                "doctor_id": doctor_id,
                "touchpoint": next_tp_number,
                "error": send_result.get("error") or str(send_result),
            })

    # Logar resultado
    if not dry_run and doctor_client_id:
        log_agent_run(
            client_id=doctor_client_id,
            status="success" if not summary["errors"] else "warning",
            details=summary,
        )

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Hepia — executar cadência proativa")
    parser.add_argument("--client-id", default=None, help="Filtrar por client UUID (opcional)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Simular sem enviar mensagens reais")
    args = parser.parse_args()

    result = run_cadence(client_id=args.client_id, dry_run=args.dry_run)

    print(json.dumps(result, ensure_ascii=False, indent=2))

    if result.get("errors"):
        sys.exit(1)
