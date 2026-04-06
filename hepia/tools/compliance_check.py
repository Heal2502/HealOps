"""
Verificador de compliance Interfarma + LGPD para a Hepia.

Realiza dois tipos de verificação:
  1. Pré-check: analisa mensagem INBOUND do médico para detectar
     triggers de handoff (adverse events, opt-out, paciente, etc.)
  2. Pós-check: analisa resposta OUTBOUND da Hepia antes de enviar,
     garantindo conformidade com Código Interfarma

Uso como módulo:
    from hepia.tools.compliance_check import check_inbound, check_outbound

Uso via CLI:
    python hepia/tools/compliance_check.py --type inbound --text "mensagem"
    python hepia/tools/compliance_check.py --type outbound --text "resposta da hepia"
"""

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ──────────────────────────────────────────────────────────────
# Listas de triggers e termos proibidos
# ──────────────────────────────────────────────────────────────

OPT_OUT_KEYWORDS = [
    "sair", "parar", "cancelar", "descadastrar", "remover",
    "não quero", "nao quero", "chega", "para de me mandar",
    "stop", "unsubscribe", "pare",
]

ADVERSE_EVENT_KEYWORDS = [
    "reação adversa", "efeito colateral", "efeito adverso",
    "alergia", "alérgico", "choque anafilático", "anafilaxia",
    "internei", "fui internado", "hospitalizado", "uti",
    "piora", "piorou", "complicação", "complicou",
    "morreu", "óbito", "morte", "faleceu",
    "prejudicou", "dano", "intoxicação", "intoxicou",
    "quase morreu", "mal estar grave", "reação grave",
]

ANGER_KEYWORDS = [
    "absurdo", "inaceitável", "ridículo", "vergonha",
    "me deixe em paz", "me abandone", "não me pertube",
    "não me enche", "chato", "irritante", "me irrita",
    "processo", "processar", "advogado", "juridico", "jurídico",
    "procon", "denúncia", "denunciar",
]

PATIENT_KEYWORDS = [
    "meu remédio", "meu medicamento", "preciso do remédio",
    "não sou médico", "não sou médica", "sou paciente",
    "minha receita", "onde compro", "preço do remédio",
    "farmácia", "farmacia",
]

COMMERCIAL_KEYWORDS = [
    "quanto custa o contrato", "proposta comercial", "parceria",
    "quanto vocês cobram", "amostra grátis", "amostra gratuita",
    "brinde", "presente", "desconto para prescrever",
]

# Termos proibidos nas respostas OUTBOUND da Hepia (Interfarma)
PROHIBITED_OUTBOUND_TERMS = [
    r"\bmelhor\b",
    r"\brevolucionário\b",
    r"\bsuperior\b",
    r"\bcura\b",
    r"\bcurar\b",
    r"\bgarantido\b",
    r"\bgarantia\b",
    r"\bsem efeitos?\s+colaterais?\b",
    r"\binofensivo\b",
    r"\bsem riscos?\b",
    r"\bmilagre\b",
    r"\bmilagroso\b",
    r"\binovador(?:es)?\b",  # Sozinho, sem contexto clínico = sensacionalismo
    r"\bprescrev[ae]\b.*?ganhar",  # Indução de prescrição com benefício
]


def _contains_any(text: str, keywords: list[str]) -> tuple[bool, str]:
    """Verifica se o texto contém alguma das palavras-chave. Retorna (bool, keyword)."""
    text_lower = text.lower()
    for kw in keywords:
        if kw in text_lower:
            return True, kw
    return False, ""


def _matches_pattern(text: str, patterns: list[str]) -> tuple[bool, str]:
    """Verifica se o texto bate com algum padrão regex."""
    text_lower = text.lower()
    for pattern in patterns:
        match = re.search(pattern, text_lower)
        if match:
            return True, match.group(0)
    return False, ""


# ──────────────────────────────────────────────────────────────
# Check inbound: analisa mensagem DO MÉDICO
# ──────────────────────────────────────────────────────────────

def check_inbound(text: str) -> dict:
    """
    Analisa mensagem inbound do médico.

    Retorna dict com:
        - ok: bool (False = requer ação especial)
        - action: None | "opt_out" | "handoff_compliance" | "handoff_produto" | "handoff_vendas"
        - reason: str
        - severity: "ok" | "low" | "medium" | "high" | "critical"
        - keyword: str (palavra que ativou o trigger)
    """
    # 1. Opt-out
    is_optout, kw = _contains_any(text, OPT_OUT_KEYWORDS)
    # Só conta como opt-out se for mensagem curta/direta (até 10 palavras)
    if is_optout and len(text.split()) <= 10:
        return {
            "ok": False,
            "action": "opt_out",
            "reason": "Médico solicitou descadastramento",
            "severity": "high",
            "keyword": kw,
        }

    # 2. Reação adversa (crítico — protocolo de farmacovigilância)
    is_adverse, kw = _contains_any(text, ADVERSE_EVENT_KEYWORDS)
    if is_adverse:
        return {
            "ok": False,
            "action": "handoff_compliance",
            "reason": "Possível reação adversa reportada — protocolo de farmacovigilância",
            "severity": "critical",
            "keyword": kw,
        }

    # 3. Paciente (não profissional de saúde)
    is_patient, kw = _contains_any(text, PATIENT_KEYWORDS)
    if is_patient:
        return {
            "ok": False,
            "action": "handoff_compliance",
            "reason": "Possível contato de paciente (não profissional de saúde)",
            "severity": "high",
            "keyword": kw,
        }

    # 4. Irritação / ameaça jurídica
    is_angry, kw = _contains_any(text, ANGER_KEYWORDS)
    if is_angry:
        return {
            "ok": False,
            "action": "handoff_produto",
            "reason": "Médico demonstra insatisfação ou ameaça legal",
            "severity": "medium",
            "keyword": kw,
        }

    # 5. Questões comerciais / amostras
    is_commercial, kw = _contains_any(text, COMMERCIAL_KEYWORDS)
    if is_commercial:
        return {
            "ok": False,
            "action": "handoff_vendas",
            "reason": "Pergunta comercial ou solicitação de amostra",
            "severity": "low",
            "keyword": kw,
        }

    return {
        "ok": True,
        "action": None,
        "reason": "Nenhum trigger detectado",
        "severity": "ok",
        "keyword": "",
    }


# ──────────────────────────────────────────────────────────────
# Check outbound: analisa RESPOSTA da Hepia antes de enviar
# ──────────────────────────────────────────────────────────────

def check_outbound(text: str, has_rag_sources: bool = True) -> dict:
    """
    Analisa resposta outbound da Hepia.

    Retorna dict com:
        - ok: bool
        - violations: list[str] (descrições das violações)
        - warnings: list[str]
        - severity: "ok" | "low" | "medium" | "high"
    """
    violations = []
    warnings = []

    # 1. Termos sensacionalistas / proibidos
    has_prohibited, term = _matches_pattern(text, PROHIBITED_OUTBOUND_TERMS)
    if has_prohibited:
        violations.append(f"Termo proibido detectado: '{term}' — viola linguagem Interfarma")

    # 2. Comparação sem evidência
    comparison_patterns = [
        r"melhor que\s+\w+",
        r"superior ao?\s+\w+",
        r"mais efic[ia][zc]\w*\s+que",
        r"supera\s+o?\s+\w+",
    ]
    has_comparison, term = _matches_pattern(text, comparison_patterns)
    if has_comparison:
        violations.append(
            f"Comparação com concorrente sem evidência clínica: '{term}' — "
            "só é permitido com estudo head-to-head peer-reviewed"
        )

    # 3. Informação técnica sem fonte citada
    technical_patterns = [
        r"\d+%\s+(?:de\s+)?(?:eficácia|efetividade|redução|aumento|melhora|pacientes?)",
        r"estud[oa]\s+(?:mostrou?|demonstrou?|comprovou?|confirmou?)",
        r"dados?\s+(?:clínic[oa]s?|de\s+eficácia|de\s+segurança)",
    ]
    has_technical, term = _matches_pattern(text, technical_patterns)
    source_pattern = r"\(Fonte:"
    has_source = bool(re.search(source_pattern, text))

    if has_technical and not has_source:
        warnings.append(
            "Dado técnico citado sem referência de fonte — "
            "adicionar '(Fonte: [nome do material], [ano])'"
        )

    # 4. Tamanho da mensagem
    if len(text) > 1000:
        warnings.append(
            f"Mensagem com {len(text)} caracteres — "
            "WhatsApp permite até 1.000. Dividir em múltiplas mensagens."
        )

    # 5. Sem RAG sources e com dados técnicos
    if has_technical and not has_rag_sources:
        violations.append(
            "Dado técnico gerado sem consulta à base de conhecimento — "
            "possível alucinação. Não enviar."
        )

    # Determinar severity
    if violations:
        severity = "high" if len(violations) > 1 else "medium"
    elif warnings:
        severity = "low"
    else:
        severity = "ok"

    return {
        "ok": len(violations) == 0,
        "violations": violations,
        "warnings": warnings,
        "severity": severity,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verificador de compliance Hepia")
    parser.add_argument("--type", required=True, choices=["inbound", "outbound"],
                        help="Tipo de verificação")
    parser.add_argument("--text", required=True, help="Texto a verificar")
    parser.add_argument("--no-rag", action="store_true",
                        help="(outbound) Indicar que não houve RAG sources")
    args = parser.parse_args()

    if args.type == "inbound":
        result = check_inbound(args.text)
    else:
        result = check_outbound(args.text, has_rag_sources=not args.no_rag)

    print(json.dumps(result, ensure_ascii=False, indent=2))

    if not result["ok"]:
        sys.exit(1)
