// supabase/functions/setup-hepia-client/index.ts
// Edge Function que cria campanha e knowledge_base_items para um cliente
// após o onboarding agent ter preenchido os templates.
//
// POST /setup-hepia-client
//   Body: {
//     client_id: string,           // UUID do cliente (já existe em clients)
//     slug: string,                // slug do cliente
//     campaign_name: string,       // nome da campanha
//     product_summary: string,     // resumo do produto (primeiros 500 chars)
//     materials: [                 // lista de materiais
//       { title, type, file_url }
//     ],
//     doctors?: [                  // opcional — inserir médicos se CSV disponível
//       { name, crm, specialty, state, status, opted_out, campaign_id? }
//     ]
//   }
//
// Auth: Authorization: Bearer {AGENT_API_KEY}
// Deploy: supabase functions deploy setup-hepia-client

import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
};

function makeAdminClient() {
  return createClient(
    Deno.env.get("SUPABASE_URL") ?? "",
    Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "",
  );
}

function isAuthorized(req: Request): boolean {
  const token = (req.headers.get("Authorization") ?? "").replace("Bearer ", "").trim();
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
  const agentKey = Deno.env.get("AGENT_API_KEY") ?? "";
  return (serviceKey.length > 0 && token === serviceKey) ||
         (agentKey.length > 0 && token === agentKey);
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  if (!isAuthorized(req)) {
    return new Response(
      JSON.stringify({ error: "Unauthorized" }),
      { status: 401, headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  if (req.method !== "POST") {
    return new Response(
      JSON.stringify({ error: "Use POST" }),
      { status: 405, headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  let body: {
    slug?: string;
    client_id?: string;  // opcional — se não informado, resolvido pelo slug
    campaign_name?: string;
    product_summary?: string;
    materials?: { title: string; type: string; file_url: string }[];
    doctors?: {
      name: string;
      crm?: string;
      specialty?: string;
      state?: string;
      status?: string;
      opted_out?: boolean;
    }[];
  };

  try {
    body = await req.json();
  } catch {
    return new Response(
      JSON.stringify({ error: "Body JSON inválido" }),
      { status: 400, headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  const { slug, campaign_name, product_summary, materials = [], doctors = [] } = body;

  if (!slug) {
    return new Response(
      JSON.stringify({ error: "slug é obrigatório" }),
      { status: 400, headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  const sb = makeAdminClient();

  // ── 1. Resolver cliente pelo slug (service_role ignora RLS) ──
  const lookupQuery = body.client_id
    ? sb.from("clients").select("id, name").eq("id", body.client_id).maybeSingle()
    : sb.from("clients").select("id, name").eq("slug", slug).maybeSingle();

  const { data: clientRow, error: clientErr } = await lookupQuery;

  if (clientErr || !clientRow) {
    return new Response(
      JSON.stringify({ error: `Cliente não encontrado para slug='${slug}'` }),
      { status: 404, headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  const client_id: string = clientRow.id;

  const errors: string[] = [];
  let campaign_id: string | null = null;
  let kb_items_count = 0;
  let doctors_count = 0;

  // ── 2. Inserir knowledge_base_items (skip duplicatas por título) ──
  if (materials.length > 0) {
    // Buscar títulos já existentes para este cliente
    const { data: existing } = await sb
      .from("knowledge_base_items")
      .select("title")
      .eq("client_id", client_id);

    const existingTitles = new Set((existing ?? []).map((r: { title: string }) => r.title.toLowerCase()));
    const newMaterials = materials.filter((m) => !existingTitles.has(m.title.toLowerCase()));

    if (newMaterials.length > 0) {
      const rows = newMaterials.map((m) => ({
        client_id,
        title: m.title,
        type: m.type,
        file_url: m.file_url,
        has_embedding: false,
        embedding_status: "pending",
      }));

      const { error: kbErr } = await sb.from("knowledge_base_items").insert(rows);
      if (kbErr) {
        errors.push(`knowledge_base_items: ${kbErr.message}`);
      } else {
        kb_items_count = newMaterials.length;
      }
    } else {
      kb_items_count = 0; // todos já existiam
    }
  }

  // ── 3. Criar campanha (skip se já existir para este cliente) ──
  const { data: existingCampaign } = await sb
    .from("campaigns")
    .select("id")
    .eq("client_id", client_id)
    .eq("status", "draft")
    .maybeSingle();

  if (existingCampaign) {
    campaign_id = existingCampaign.id;
  } else {
    const { data: newCampaign, error: campErr } = await sb
      .from("campaigns")
      .insert({
        client_id,
        name: campaign_name ?? `Campanha ${clientRow.name}`,
        description: product_summary?.substring(0, 500) ?? "",
        status: "draft",
      })
      .select("id")
      .single();

    if (campErr) {
      errors.push(`campaigns: ${campErr.message}`);
    } else {
      campaign_id = newCampaign.id;
    }
  }

  // ── 4. Inserir médicos (opcional) ──
  if (doctors.length > 0 && campaign_id) {
    const doctorRows = doctors.map((d) => ({
      client_id,
      campaign_id,
      name: d.name,
      crm: d.crm ?? null,
      specialty: d.specialty ?? null,
      state: d.state ?? null,
      status: d.status ?? "pending",
      opted_out: d.opted_out ?? false,
    }));

    const { error: docErr } = await sb.from("doctors").insert(doctorRows);
    if (docErr) {
      errors.push(`doctors: ${docErr.message}`);
    } else {
      doctors_count = doctorRows.length;
    }
  }

  const ok = errors.length === 0;

  return new Response(
    JSON.stringify({
      ok,
      client_id,
      slug,
      campaign_id,
      kb_items_count,
      doctors_count,
      errors: errors.length > 0 ? errors : undefined,
    }),
    {
      status: ok ? 200 : 207,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    },
  );
});
