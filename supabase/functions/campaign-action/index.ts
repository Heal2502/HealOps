// supabase/functions/campaign-action/index.ts
// Edge Function para acoes de campanha (pausar/retomar).
// Somente client_users com role 'admin' podem usar.
// Deploy: supabase functions deploy campaign-action

import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
};

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  if (req.method !== "POST") {
    return new Response(JSON.stringify({ error: "Metodo nao permitido" }), {
      status: 405,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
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

    // Verificar role admin
    const { data: clientUser } = await supabase
      .from("client_users")
      .select("client_id, role")
      .eq("auth_user_id", user.id)
      .single();

    if (!clientUser || clientUser.role !== "admin") {
      return new Response(JSON.stringify({ error: "Apenas administradores podem executar acoes" }), {
        status: 403,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    const body = await req.json();
    const { campaign_id, action } = body;

    if (!campaign_id || !action) {
      return new Response(JSON.stringify({ error: "campaign_id e action sao obrigatorios" }), {
        status: 400,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    // Verificar que a campanha pertence ao client_id do usuario
    const { data: campaign, error: campError } = await supabase
      .from("campaigns")
      .select("id, status, client_id")
      .eq("id", campaign_id)
      .eq("client_id", clientUser.client_id)
      .single();

    if (campError || !campaign) {
      return new Response(JSON.stringify({ error: "Campanha nao encontrada" }), {
        status: 404,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    let newStatus: string;

    switch (action) {
      case "pause":
        if (campaign.status !== "active") {
          return new Response(JSON.stringify({ error: "Somente campanhas ativas podem ser pausadas" }), {
            status: 400,
            headers: { ...corsHeaders, "Content-Type": "application/json" },
          });
        }
        newStatus = "paused";
        break;

      case "resume":
        if (campaign.status !== "paused") {
          return new Response(JSON.stringify({ error: "Somente campanhas pausadas podem ser retomadas" }), {
            status: 400,
            headers: { ...corsHeaders, "Content-Type": "application/json" },
          });
        }
        newStatus = "active";
        break;

      default:
        return new Response(JSON.stringify({ error: "Acao invalida. Use: pause, resume" }), {
          status: 400,
          headers: { ...corsHeaders, "Content-Type": "application/json" },
        });
    }

    // Atualizar status da campanha
    const { error: updateError } = await supabase
      .from("campaigns")
      .update({ status: newStatus })
      .eq("id", campaign_id);

    if (updateError) {
      return new Response(JSON.stringify({ error: updateError.message }), {
        status: 500,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    return new Response(
      JSON.stringify({
        success: true,
        campaign_id,
        previous_status: campaign.status,
        new_status: newStatus,
      }),
      { headers: { ...corsHeaders, "Content-Type": "application/json" } }
    );
  } catch (err) {
    return new Response(JSON.stringify({ error: (err as Error).message }), {
      status: 500,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
  }
});
