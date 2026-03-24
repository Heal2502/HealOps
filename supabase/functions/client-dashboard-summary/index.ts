// supabase/functions/client-dashboard-summary/index.ts
// Edge Function que retorna todos os dados do dashboard cliente em uma chamada.
// Deploy: supabase functions deploy client-dashboard-summary

import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
};

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  try {
    const supabase = createClient(
      Deno.env.get("SUPABASE_URL") ?? "",
      Deno.env.get("SUPABASE_ANON_KEY") ?? "",
      { global: { headers: { Authorization: req.headers.get("Authorization")! } } }
    );

    // Verificar autenticacao
    const { data: { user }, error: authError } = await supabase.auth.getUser();
    if (authError || !user) {
      return new Response(JSON.stringify({ error: "Nao autorizado" }), {
        status: 401,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    // Obter client_id do usuario
    const { data: clientUser } = await supabase
      .from("client_users")
      .select("client_id, role")
      .eq("auth_user_id", user.id)
      .single();

    if (!clientUser) {
      return new Response(JSON.stringify({ error: "Usuario nao vinculado a um cliente" }), {
        status: 403,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    const clientId = clientUser.client_id;

    // Buscar dados em paralelo (RLS filtra automaticamente por client_id)
    const [campaigns, messageStats, compliance, onboarding, materials] = await Promise.all([
      supabase.from("v_campaign_overview").select("*").eq("client_id", clientId),
      supabase.from("v_message_stats").select("*").eq("client_id", clientId),
      supabase.from("v_compliance_summary").select("*").eq("client_id", clientId).order("audit_day", { ascending: false }).limit(30),
      supabase.from("v_onboarding_progress").select("*").eq("client_id", clientId),
      supabase.from("v_knowledge_base_status").select("*").eq("client_id", clientId),
    ]);

    // Calcular KPIs
    const activeCampaigns = (campaigns.data || []).filter((c: any) => c.status === "active");
    const totalDoctors = activeCampaigns.reduce((sum: number, c: any) => sum + (c.active_doctors || 0), 0);
    const avgReadRate = messageStats.data?.length
      ? messageStats.data.reduce((sum: number, m: any) => sum + (m.read_rate_pct || 0), 0) / messageStats.data.length
      : 0;
    const latestCompliance = compliance.data?.[0];

    const summary = {
      client_id: clientId,
      role: clientUser.role,
      kpis: {
        total_active_doctors: totalDoctors,
        active_campaigns: activeCampaigns.length,
        avg_read_rate_pct: Math.round(avgReadRate),
        compliance_score_pct: latestCompliance?.compliance_score_pct ?? 100,
      },
      campaigns: campaigns.data || [],
      message_stats: messageStats.data || [],
      compliance_trend: compliance.data || [],
      onboarding: onboarding.data || [],
      materials: materials.data || [],
      generated_at: new Date().toISOString(),
    };

    return new Response(JSON.stringify(summary), {
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
  } catch (err) {
    return new Response(JSON.stringify({ error: (err as Error).message }), {
      status: 500,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
  }
});
