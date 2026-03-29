"""
Valida se a pasta received/ de um cliente contém todos os materiais necessários
para preencher os templates de onboarding.

Uso:
    python agents/onboarding/tools/validate_materials.py --slug farmacia-x

Retorna JSON com:
    { "ok": true/false, "missing": [...], "warnings": [...], "present": [...] }
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


import argparse
import json
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TMP_DIR = os.path.join(ROOT_DIR, ".tmp")

# Extensões aceitas por categoria de material
MEDIA_EXTENSIONS = {".jpeg", ".jpg", ".jfif", ".png", ".gif", ".webp", ".mp4", ".mp3", ".wav", ".pdf", ".docx", ".doc"}
CSV_EXTENSIONS = {".csv"}
DOC_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt", ".md"}

# Materiais obrigatórios (cadência proativa) — pelo menos um arquivo com esse prefixo
REQUIRED_CADENCE_MATERIALS = [
    ("eficacia", 1, "Material de eficácia (índice 1 da cadência)"),
    ("seguranca", 2, "Material de segurança (índice 2 da cadência)"),
    ("modo_de_uso", 3, "Material de modo de uso (índice 3 da cadência)"),
    ("mecanismo_acao", 4, "Material de mecanismo de ação (índice 4 da cadência)"),
    ("preco", 5, "Material de preço/custo (índice 5 da cadência)"),
    ("material_avancado", 6, "Material avançado/KOL (índice 6 da cadência)"),
]

# Materiais de documento de produto
REQUIRED_PRODUCT_DOC = "bula"  # Arquivo contendo 'bula' no nome

# CSV de médicos
REQUIRED_DOCTOR_BASE = "medicos"

# Templates preenchidos pelo cliente (verificar se estão presentes)
REQUIRED_TEMPLATES_FILLED = [
    ("01_product_brief", "Especificação do produto (Template 01)"),
    ("02_content_library", "Biblioteca de conteúdo (Template 02)"),
    ("03_cadence_plan", "Plano de cadência (Template 03)"),
    ("05_compliance_rules", "Regras de compliance (Template 05)"),
    ("07_brand_voice", "Guia de tom de voz (Template 07)"),
]

DOCTOR_CSV_REQUIRED_COLUMNS = {"nome", "crm", "estado_crm", "especialidade", "telefone", "consent_status"}
VALID_CONSENT_STATUS = {"pending", "opted_in"}
# Mapeamento de valores alternativos enviados pelo frontend
CONSENT_STATUS_MAP = {
    "accepted": "opted_in",
    "approved": "opted_in",
    "yes": "opted_in",
    "declined": "opted_out",
    "rejected": "opted_out",
    "no": "opted_out",
}
VALID_UF = {"AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT","MS","MG","PA","PB","PR","PE","PI","RJ","RN","RS","RO","RR","SC","SP","SE","TO"}


def get_received_dir(slug: str) -> str:
    return os.path.join(TMP_DIR, f"onboarding_{slug}", "received")


def list_files(directory: str) -> list[str]:
    if not os.path.exists(directory):
        return []
    return os.listdir(directory)


def find_file_starting_with(files: list[str], prefix: str) -> str | None:
    for f in files:
        name_lower = f.lower()
        if name_lower.startswith(prefix.lower()):
            return f
    return None


def normalize_phone(phone: str) -> str:
    """Normaliza telefone: remove formatacao, adiciona DDI 55 se necessario."""
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) in (10, 11):  # DDD+numero sem DDI
        digits = "55" + digits
    return digits


def normalize_consent(consent: str) -> str:
    """Mapeia valores alternativos de consent_status para os valores canônicos."""
    c = consent.strip().lower()
    return CONSENT_STATUS_MAP.get(c, c)


def validate_doctor_csv(csv_path: str) -> list[str]:
    """Valida e normaliza o CSV de médicos. Reescreve o arquivo com dados normalizados. Retorna lista de erros."""
    errors = []
    try:
        import csv
        with open(csv_path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            columns = set(c.strip().lower() for c in fieldnames)
            missing_cols = DOCTOR_CSV_REQUIRED_COLUMNS - columns
            if missing_cols:
                errors.append(f"CSV de médicos: colunas obrigatórias ausentes: {sorted(missing_cols)}")
                return errors

            rows = list(reader)

        normalized_rows = []
        for i, row in enumerate(rows, start=2):
            nome = (row.get("nome") or "").strip()
            telefone = normalize_phone((row.get("telefone") or "").strip())
            crm = (row.get("crm") or "").strip()
            estado_crm = (row.get("estado_crm") or "").strip().upper()
            consent = normalize_consent(row.get("consent_status") or "")

            if not nome:
                errors.append(f"Linha {i}: campo 'nome' vazio")
            if not telefone:
                errors.append(f"Linha {i}: campo 'telefone' vazio")
            elif not telefone.isdigit() or len(telefone) < 12:
                errors.append(f"Linha {i}: telefone '{telefone}' nao normalizavel (esperado DDI+DDD+numero >= 12 digitos)")
            if not crm.isdigit():
                errors.append(f"Linha {i}: CRM '{crm}' invalido (somente digitos)")
            if estado_crm not in VALID_UF:
                errors.append(f"Linha {i}: estado_crm '{estado_crm}' invalido (UF de 2 letras)")
            if consent not in VALID_CONSENT_STATUS and consent not in ("opted_out",):
                errors.append(f"Linha {i}: consent_status '{consent}' invalido")

            normalized_row = dict(row)
            normalized_row["telefone"] = telefone
            normalized_row["consent_status"] = consent
            normalized_rows.append(normalized_row)

            if len(errors) >= 10:
                errors.append("... (muitos erros, verificar arquivo completo)")
                break

        # Reescrever CSV normalizado (sem erros de parse, apenas erros irrecuperaveis bloqueiam)
        if not errors:
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(normalized_rows)

    except UnicodeDecodeError:
        errors.append("CSV de medicos: encoding invalido. Salve como UTF-8.")
    except Exception as e:
        errors.append(f"Erro ao ler CSV de medicos: {e}")
    return errors


def cmd_validate(slug: str) -> dict:
    received_dir = get_received_dir(slug)
    files = list_files(received_dir)
    files_lower = [f.lower() for f in files]

    missing = []
    warnings = []
    present = []
    csv_errors = []

    if not os.path.exists(received_dir):
        return {
            "ok": False,
            "slug": slug,
            "missing": [f"Pasta received/ não existe em .tmp/onboarding_{slug}/"],
            "warnings": [],
            "present": [],
            "csv_errors": [],
        }

    # 1. Verificar materiais de cadência obrigatórios
    for prefix, index, description in REQUIRED_CADENCE_MATERIALS:
        found = find_file_starting_with(files, prefix)
        if found:
            present.append(f"TP{index} — {found}")
        else:
            missing.append(f"TP{index} — {description} (arquivo iniciando com '{prefix}', ex: {prefix}.jpeg / .png / .pdf)")

    # 2. Verificar bula do produto
    bula_found = find_file_starting_with(files, REQUIRED_PRODUCT_DOC)
    if bula_found:
        present.append(f"Bula — {bula_found}")
    else:
        missing.append("Bula do produto (arquivo iniciando com 'bula', ex: bula_completa.pdf)")

    # 3. Verificar CSV de médicos
    medicos_found = find_file_starting_with(files, REQUIRED_DOCTOR_BASE)
    if medicos_found:
        csv_path = os.path.join(received_dir, medicos_found)
        ext = os.path.splitext(medicos_found)[1].lower()
        if ext not in CSV_EXTENSIONS:
            warnings.append(f"Base de médicos '{medicos_found}' não é um CSV — converter para .csv")
        else:
            csv_errors = validate_doctor_csv(csv_path)
            if csv_errors:
                present.append(f"Base de médicos — {medicos_found} (com erros de formato)")
            else:
                present.append(f"Base de médicos — {medicos_found} OK")
    else:
        missing.append("Base de médicos (arquivo 'medicos.csv')")

    # 4. Verificar templates preenchidos pelo cliente
    for prefix, description in REQUIRED_TEMPLATES_FILLED:
        found = find_file_starting_with(files, prefix)
        if found:
            present.append(f"Template — {found}")
        else:
            warnings.append(f"Template não encontrado em received/: {description} ('{prefix}.md') — o agente tentará preencher automaticamente se o material de produto estiver presente")

    # 5. Materiais extras detectados
    known_prefixes = {p for p, _, _ in REQUIRED_CADENCE_MATERIALS} | {REQUIRED_PRODUCT_DOC, REQUIRED_DOCTOR_BASE}
    known_prefixes.update(p for p, _ in REQUIRED_TEMPLATES_FILLED)
    for f in files:
        is_known = any(f.lower().startswith(p.lower()) for p in known_prefixes)
        if not is_known:
            ext = os.path.splitext(f)[1].lower()
            if ext in MEDIA_EXTENSIONS:
                warnings.append(f"Arquivo extra detectado (não mapeado na cadência): {f} — adicione ao Template 02")

    ok = len(missing) == 0 and len(csv_errors) == 0

    return {
        "ok": ok,
        "slug": slug,
        "received_dir": received_dir,
        "present": present,
        "missing": missing,
        "warnings": warnings,
        "csv_errors": csv_errors,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Valida materiais de onboarding do cliente")
    parser.add_argument("--slug", required=True, help="Slug do cliente (ex: laboratorio-abc)")
    args = parser.parse_args()

    result = cmd_validate(args.slug)
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if not result["ok"]:
        sys.exit(1)
