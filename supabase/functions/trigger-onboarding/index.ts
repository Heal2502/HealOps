// supabase/functions/trigger-onboarding/index.ts
// Edge Function que serve como bridge entre o Lovable (frontend) e o agente Claude Code.
//
// GET  /trigger-onboarding
//   — Usado pelo agente Claude Code (service role) para buscar o próximo
//     comando run_onboarding pendente e marcá-lo como processing.
//
// POST /trigger-onboarding
//   — Usado pelo agente Claude Code para marcar o comando como
//     completed ou failed e atualizar onboarding_submissions.
//
// Auth: Authorization: Bearer {SUPABASE_SERVICE_ROLE_KEY}
// Deploy: supabase functions deploy trigger-onboarding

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
      JSON.stringify({ error: "Unauthorized — service role key required" }),
      { status: 401, headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  const sb = makeAdminClient();

  // ── GET: retorna o próximo comando run_onboarding pendente ──
  if (req.method === "GET") {
    const { data: command, error } = await sb
      .from("agent_commands")
      .select("id, client_id, command_type, payload, status, created_at, clients(name, slug)")
      .eq("command_type", "run_onboarding")
      .eq("status", "pending")
      .order("created_at", { ascending: true })
      .limit(1)
      .maybeSingle();

    if (error) {
      return new Response(
        JSON.stringify({ error: error.message }),
        { status: 500, headers: { ...corsHeaders, "Content-Type": "application/json" } },
      );
    }

    if (!command) {
      return new Response(
        JSON.stringify({ command: null, message: "Nenhum comando pendente" }),
        { headers: { ...corsHeaders, "Content-Type": "application/json" } },
      );
    }

    // Marcar como processing
    await sb
      .from("agent_commands")
      .update({ status: "processing" })
      .eq("id", command.id);

    await sb
      .from("onboarding_submissions")
      .update({ status: "processing" })
      .eq("agent_command_id", command.id);

    return new Response(
      JSON.stringify({ command }),
      { headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  // ── POST: marca o comando como completed ou failed ──
  if (req.method === "POST") {
    let body: { command_id?: string; status?: string; result?: unknown; error_message?: string };
    try {
      body = await req.json();
    } catch {
      return new Response(
        JSON.stringify({ error: "Body JSON inválido" }),
        { status: 400, headers: { ...corsHeaders, "Content-Type": "application/json" } },
      );
    }

    const { command_id, status, result, error_message } = body;

    if (!command_id || !["completed", "failed"].includes(status ?? "")) {
      return new Response(
        JSON.stringify({ error: "command_id e status ('completed' | 'failed') são obrigatórios" }),
        { status: 400, headers: { ...corsHeaders, "Content-Type": "application/json" } },
      );
    }

    const now = new Date().toISOString();

    const { error: cmdErr } = await sb
      .from("agent_commands")
      .update({
        status,
        result: result ?? null,
        completed_at: now,
      })
      .eq("id", command_id);

    if (cmdErr) {
      return new Response(
        JSON.stringify({ error: `agent_commands update: ${cmdErr.message}` }),
        { status: 500, headers: { ...corsHeaders, "Content-Type": "application/json" } },
      );
    }

    const { error: subErr } = await sb
      .from("onboarding_submissions")
      .update({
        status: status === "completed" ? "completed" : "failed",
        error_message: error_message ?? null,
        completed_at: status === "completed" ? now : null,
      })
      .eq("agent_command_id", command_id);

    if (subErr) {
      return new Response(
        JSON.stringify({ error: `onboarding_submissions update: ${subErr.message}` }),
        { status: 500, headers: { ...corsHeaders, "Content-Type": "application/json" } },
      );
    }

    return new Response(
      JSON.stringify({ ok: true, command_id, status }),
      { headers: { ...corsHeaders, "Content-Type": "application/json" } },
    );
  }

  return new Response(
    JSON.stringify({ error: "Método não permitido. Use GET ou POST." }),
    { status: 405, headers: { ...corsHeaders, "Content-Type": "application/json" } },
  );
});
