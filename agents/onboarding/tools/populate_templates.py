"""
Preenche os templates genéricos de onboarding com as informações reais do cliente,
usando Claude para ler os materiais recebidos e extrair/estruturar as informações.

Uso:
    python agents/onboarding/tools/populate_templates.py --slug farmacia-x

Requisitos:
    - Pasta .tmp/onboarding_{slug}/received/ com materiais do cliente
    - Pasta agents/onboarding/templates/ com templates genéricos
    - ANTHROPIC_API_KEY no .env

Output:
    - .tmp/onboarding_{slug}/filled/ com 7 templates preenchidos
    - .tmp/onboarding_{slug}/filled/content_library.csv (relação de anexos)
"""

import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


import argparse
import base64
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), ".env"))

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TMP_DIR = os.path.join(ROOT_DIR, ".tmp")
TEMPLATES_DIR = os.path.join(ROOT_DIR, "agents", "onboarding", "templates")

TEMPLATES = [
    "01_product_brief.md",
    "02_content_library.md",
    "03_cadence_plan.md",
    "04_conversation_scripts.md",
    "05_compliance_rules.md",
    "06_doctor_base_spec.md",
    "07_brand_voice.md",
]


def get_dirs(slug: str) -> tuple[str, str, str]:
    base = os.path.join(TMP_DIR, f"onboarding_{slug}")
    return (
        os.path.join(base, "received"),
        os.path.join(base, "filled"),
        base,
    )


IMAGE_EXTS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".jfif": "image/jpeg"}
MAX_DIMENSION = 1568  # Claude suporta até ~1568px no lado maior


def extract_text_from_file(path: str) -> str | None:
    """Extrai texto de PDF ou DOCX. Retorna None se não conseguir."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".pdf":
            try:
                import pdfplumber
                with pdfplumber.open(path) as pdf:
                    text = "\n".join(page.extract_text() or "" for page in pdf.pages)
                    if text.strip():
                        return text
            except ImportError:
                pass
            try:
                import PyPDF2
                with open(path, "rb") as f:
                    reader = PyPDF2.PdfReader(f)
                    text = "\n".join(page.extract_text() or "" for page in reader.pages)
                    if text.strip():
                        return text
            except ImportError:
                pass
            return None  # Sem texto extraído — será enviado como imagem via PyMuPDF
        elif ext in (".docx", ".doc"):
            from docx import Document
            doc = Document(path)
            texts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    texts.append(" | ".join(c.text.strip() for c in row.cells))
            return "\n".join(texts)
        elif ext in (".txt", ".md", ".csv"):
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                return f.read()
    except Exception as e:
        return f"[Erro ao extrair texto de {os.path.basename(path)}: {e}]"
    return None


def pdf_to_images_base64(path: str, max_pages: int = 8) -> list[dict]:
    """Renderiza páginas do PDF como imagens PNG base64 via PyMuPDF."""
    try:
        import fitz
        doc = fitz.open(path)
        images = []
        for i in range(min(len(doc), max_pages)):
            pix = doc[i].get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
            data = base64.b64encode(pix.tobytes("png")).decode()
            if len(data) <= MAX_IMAGE_SIZE_BYTES * 1.37:  # base64 overhead ~37%
                images.append({
                    "filename": f"{os.path.basename(path)}_p{i+1}",
                    "media_type": "image/png",
                    "data": data,
                })
        return images
    except Exception:
        return []


def collect_received_materials(received_dir: str) -> tuple[dict[str, str], list[dict]]:
    """
    Coleta materiais da pasta received/.
    Retorna:
      - texts: dict nome_arquivo → texto extraído
      - images: list de dicts {filename, media_type, data} para Claude vision
    """
    texts = {}
    images = []

    if not os.path.exists(received_dir):
        return texts, images

    for fname in sorted(os.listdir(received_dir)):
        fpath = os.path.join(received_dir, fname)
        ext = os.path.splitext(fname)[1].lower()

        if ext in IMAGE_EXTS:
            # Imagem → redimensionar com Pillow e enviar como base64 para Claude vision
            try:
                from PIL import Image
                import io
                img = Image.open(fpath)
                # Redimensionar mantendo proporção
                w, h = img.size
                if max(w, h) > MAX_DIMENSION:
                    ratio = MAX_DIMENSION / max(w, h)
                    img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
                # Converter para RGB se necessário (RGBA, P, etc.)
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=85)
                data = base64.b64encode(buf.getvalue()).decode()
                images.append({"filename": fname, "media_type": "image/jpeg", "data": data})
                texts[fname] = f"[Imagem enviada ao Claude vision: {fname}]"
            except Exception as e:
                texts[fname] = f"[Erro ao processar imagem {fname}: {e}]"

        elif ext == ".pdf":
            text = extract_text_from_file(fpath)
            if text and text.strip():
                texts[fname] = text[:32000]  # PDFs podem ter muito conteúdo (bulas, estudos)
            else:
                # PDF sem texto → renderizar como imagens para Claude vision
                pdf_imgs = pdf_to_images_base64(fpath)
                if pdf_imgs:
                    images.extend(pdf_imgs)
                    texts[fname] = f"[PDF enviado como imagens ao Claude: {fname} — {len(pdf_imgs)} página(s)]"
                else:
                    texts[fname] = f"[PDF sem texto extraível e PyMuPDF não disponível: {fname}]"

        elif ext in (".docx", ".doc", ".txt", ".md", ".csv"):
            text = extract_text_from_file(fpath)
            if text:
                texts[fname] = text[:32000]

        elif ext in (".mp4", ".mp3", ".wav"):
            texts[fname] = f"[Arquivo de áudio/vídeo: {fname} — conteúdo não extraível automaticamente]"

    return texts, images


def build_multimodal_content(prompt_text: str, images: list[dict]) -> list:
    """Monta content blocks multimodal para a API do Claude (imagens + texto)."""
    content = []
    for img in images:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": img["media_type"], "data": img["data"]},
        })
    content.append({"type": "text", "text": prompt_text})
    return content


def build_prompt(template_name: str, template_content: str, materials_summary: str, product_info: str) -> str:
    return f"""Você está ajudando no onboarding de um cliente farmacêutico para a plataforma Hepia.

Abaixo está um template genérico que precisa ser preenchido com as informações reais do cliente.

## Template a preencher: {template_name}

{template_content}

---

## Materiais do cliente (extraídos dos arquivos enviados):

{materials_summary}

---

## Informações do produto já extraídas (de análises anteriores):

{product_info}

---

## Sua tarefa:

Preencha o template acima substituindo todos os campos em branco, [PLACEHOLDERS] e exemplos entre colchetes pelas informações reais do cliente, com base nos materiais fornecidos.

**Regras:**
1. Mantenha a estrutura e formato do template (markdown, tabelas, checkboxes)
2. Use APENAS informações presentes nos materiais do cliente — nunca inventar dados
3. Se uma informação não estiver nos materiais, deixe o campo com `[A PREENCHER pelo cliente]`
4. Para arquivos de mídia (imagens, vídeos), descreva o arquivo pelo nome e o que ele representa com base no contexto
5. Preserve todas as seções de compliance marcadas como "NÃO ALTERAR"
6. Para o template de scripts (04), use os materiais como base para preencher os placeholders de produto
7. Retorne APENAS o template preenchido em markdown, sem texto introdutório ou explicações adicionais

Template preenchido:"""


def populate_single_template(client, template_name: str, template_content: str, materials_summary: str, product_info: str, images: list[dict]) -> str:
    """Chama Claude para preencher um template, com visão para imagens."""
    prompt = build_prompt(template_name, template_content, materials_summary, product_info)
    content = build_multimodal_content(prompt, images)

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[{"role": "user", "content": content}]
    )
    return message.content[0].text


def generate_content_library_csv(client, materials: dict[str, str], product_summary: str) -> str:
    """Gera o CSV da biblioteca de conteúdo (Relação de Anexos)."""
    files_list = "\n".join(f"- {fname}: {content[:500]}" for fname, content in materials.items())

    prompt = f"""Com base nos materiais de um cliente farmacêutico, gere um CSV da biblioteca de conteúdo no formato exato abaixo.

## Arquivos disponíveis:
{files_list}

## Informações do produto:
{product_summary[:2000]}

## Formato do CSV (retornar APENAS o CSV, sem explicações):
file_name,description_for_ai,file_type,cadence_index,send_triggers

Regras:
- file_name: nome do arquivo sem extensão (ex: eficacia)
- description_for_ai: descrição detalhada do que a IA deve saber sobre esse material e o que ele mostra
- file_type: extensão do arquivo (jpeg, pdf, mp4, mp3, jfif, png, etc.)
- cadence_index: número do touchpoint (1-6) ou vazio se for material de resposta sob demanda
- send_triggers: lista separada por ponto-e-vírgula das perguntas/situações que acionam o envio deste material

Apenas para arquivos de conteúdo (não incluir medicos.csv, templates preenchidos ou arquivos de configuração).
CSV:"""

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text.strip()


def extract_product_summary(client, texts: dict[str, str], images: list[dict]) -> str:
    """Extrai resumo do produto a partir de textos e imagens dos materiais."""
    textual = {k: v for k, v in texts.items() if not v.startswith("[") or "extraído" in v}
    combined = "\n\n---\n\n".join(
        f"## {fname}\n{content[:3000]}" for fname, content in list(textual.items())[:5]
    ) if textual else "(Sem conteúdo textual extraído — analisar imagens abaixo)"

    prompt = f"""Você está analisando os materiais de um laboratório farmacêutico para onboarding na plataforma Hepia.

Abaixo estão os documentos textuais e as imagens dos materiais enviados pelo cliente.

## Conteúdo textual extraído:
{combined}

## Sua tarefa:
Analise TODO o conteúdo (textos acima + imagens enviadas) e extraia as informações essenciais do produto farmacêutico.

Retorne um resumo estruturado com:
- Nome comercial e princípio ativo
- Indicações terapêuticas (aprovadas ANVISA)
- Posologia e modo de uso
- Contraindicações principais
- Efeitos adversos relevantes
- Mecanismo de ação
- Diferenciais competitivos (com dados de eficácia e fontes se disponíveis)
- Preço e comparativo com concorrentes (se visível nas imagens)
- Qualquer outro dado clínico relevante presente nos materiais"""

    content = build_multimodal_content(prompt, images)
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{"role": "user", "content": content}]
    )
    return message.content[0].text


def cmd_populate(slug: str):
    import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print(json.dumps({"ok": False, "error": "ANTHROPIC_API_KEY não encontrada no .env"}, ensure_ascii=False))
        subprocess.run([
            sys.executable,
            os.path.join(ROOT_DIR, "orchestrator", "tools", "log_run.py"),
            "log", "--agent", "onboarding", "--status", "error",
            "--summary", f"Erro populate_templates ({slug}): ANTHROPIC_API_KEY não encontrada",
        ], cwd=ROOT_DIR)
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    received_dir, filled_dir, _ = get_dirs(slug)

    # Obter nome legível do cliente para as notificações
    checklist_path_json = os.path.join(TMP_DIR, f"onboarding_{slug}.json")
    nome_cliente = slug  # fallback
    if os.path.exists(checklist_path_json):
        with open(checklist_path_json, encoding="utf-8") as _f:
            nome_cliente = json.load(_f).get("nome", slug)

    if not os.path.exists(received_dir):
        print(json.dumps({"ok": False, "error": f"Pasta received/ não encontrada: {received_dir}"}, ensure_ascii=False))
        subprocess.run([
            sys.executable,
            os.path.join(ROOT_DIR, "orchestrator", "tools", "log_run.py"),
            "log", "--agent", "onboarding", "--status", "error",
            "--summary", f"Erro populate_templates ({slug}): pasta received/ não encontrada",
        ], cwd=ROOT_DIR)
        sys.exit(1)

    os.makedirs(filled_dir, exist_ok=True)

    print(f"[1/5] Coletando materiais de {received_dir}...")
    texts, images = collect_received_materials(received_dir)
    print(f"      {len(texts)} arquivos de texto, {len(images)} imagens para Claude vision")

    print("[2/5] Extraindo resumo do produto...")
    product_summary = extract_product_summary(client, texts, images)

    materials_summary = "\n".join(
        f"**{fname}**:\n{v[:600]}" for fname, v in texts.items()
    )

    results = []

    print("[3/5] Preenchendo templates (7 documentos)...")
    for i, template_name in enumerate(TEMPLATES, start=1):
        template_path = os.path.join(TEMPLATES_DIR, template_name)
        if not os.path.exists(template_path):
            print(f"      ⚠️  Template não encontrado: {template_name} — pulando")
            continue

        with open(template_path, encoding="utf-8") as f:
            template_content = f.read()

        print(f"      [{i}/7] {template_name}...")
        # Imagens só no primeiro template — product_summary já as analisou,
        # os demais usam apenas o product_summary como contexto visual.
        imgs_for_template = images if i == 1 else []
        filled_content = populate_single_template(client, template_name, template_content, materials_summary, product_summary, imgs_for_template)

        out_path = os.path.join(filled_dir, template_name)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(filled_content)

        results.append({"template": template_name, "status": "ok", "path": out_path})

    print("[4/5] Gerando content_library.csv...")
    csv_content = generate_content_library_csv(client, texts, product_summary)
    csv_path = os.path.join(filled_dir, "content_library.csv")
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write(csv_content)
    results.append({"template": "content_library.csv", "status": "ok", "path": csv_path})

    print("[5/5] Salvando product_summary.md...")
    summary_path = os.path.join(filled_dir, "product_summary.md")
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write(f"# Resumo do Produto — {slug}\n\nGerado em: {datetime.now().isoformat()}\n\n{product_summary}")
    results.append({"template": "product_summary.md", "status": "ok", "path": summary_path})

    output = {
        "ok": True,
        "slug": slug,
        "filled_dir": filled_dir,
        "arquivos_gerados": len(results),
        "resultados": results,
        "proximo_passo": f"Revisar os templates em {filled_dir} e aprovar antes de rodar setup_hepia_client.py",
    }
    print("\n" + json.dumps(output, ensure_ascii=False, indent=2))

    # Notificar Discord #produto
    subprocess.run([
        sys.executable,
        os.path.join(ROOT_DIR, "tools", "discord_webhook.py"),
        "--channel", "produto",
        "--message", (
            f"✍️ **Templates preenchidos: {nome_cliente}**\n"
            f"Templates prontos para revisão em .tmp/onboarding_{slug}/filled/\n"
            "Revisar os 7 arquivos e, se aprovados, acionar o Cenário C para setup no Supabase."
        ),
    ], cwd=ROOT_DIR)

    # Registrar execução
    subprocess.run([
        sys.executable,
        os.path.join(ROOT_DIR, "orchestrator", "tools", "log_run.py"),
        "log", "--agent", "onboarding", "--status", "success",
        "--summary", f"Templates preenchidos: {nome_cliente} ({slug})",
    ], cwd=ROOT_DIR)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Preenche templates de onboarding com dados do cliente")
    parser.add_argument("--slug", required=True, help="Slug do cliente (ex: laboratorio-abc)")
    args = parser.parse_args()
    cmd_populate(args.slug)
