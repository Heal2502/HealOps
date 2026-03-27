// lovable/src/pages/client/OnboardingHub.tsx
// Página /client/onboarding — Upload de materiais para configuração do agente Hepia.
//
// Adicionar à rota no App.tsx:
//   <Route path="/client/onboarding" element={<ProtectedRoute><OnboardingHub /></ProtectedRoute>} />
//
// Requer:
//   - useClientContext() exportando { clientId, clientName, clientSlug, role }
//   - supabase client em @/integrations/supabase/client
//   - shadcn-ui: Button, Card, Badge, Progress, Alert, Tooltip
//   - Storage bucket "client-materials" criado via 004_onboarding_hub.sql

import React, { useState, useEffect, useCallback, useRef } from "react";
import { useQueryClient, useQuery } from "@tanstack/react-query";
import { supabase } from "@/integrations/supabase/client";
import { useClientContext } from "@/contexts/ClientContext";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  Upload,
  CheckCircle,
  Clock,
  AlertCircle,
  FileText,
  Image,
  Film,
  Music,
  X,
  HelpCircle,
  RefreshCw,
} from "lucide-react";

// ─────────────────────────────────────────────────────────────
// Types
// ─────────────────────────────────────────────────────────────
type SubmissionStatus =
  | "collecting"
  | "submitted"
  | "processing"
  | "completed"
  | "failed";

interface FileSlotDef {
  prefix: string;
  label: string;
  description: string;
  accepts: string;
  cadenceIndex: number | null;
  isCSV: boolean;
}

interface UploadedFileRecord {
  prefix: string;
  original_name: string;
  storage_path: string;
  type: string;
  cadence_index: number | null;
}

interface OnboardingSubmission {
  id: string;
  client_id: string;
  status: SubmissionStatus;
  agent_command_id: string | null;
  files_uploaded: UploadedFileRecord[];
  error_message: string | null;
  submitted_at: string | null;
  completed_at: string | null;
  created_at: string;
}

// ─────────────────────────────────────────────────────────────
// Constantes
// ─────────────────────────────────────────────────────────────
const FILE_SLOTS: FileSlotDef[] = [
  {
    prefix: "eficacia",
    label: "Eficácia",
    description: "Dados de eficácia vs concorrentes (TP 1)",
    accepts: ".jpeg,.jpg,.png,.pdf",
    cadenceIndex: 1,
    isCSV: false,
  },
  {
    prefix: "seguranca",
    label: "Segurança",
    description: "Segurança e tolerabilidade (TP 2)",
    accepts: ".jpeg,.jpg,.png,.pdf",
    cadenceIndex: 2,
    isCSV: false,
  },
  {
    prefix: "modo_de_uso",
    label: "Modo de Uso",
    description: "Instruções de administração (TP 3)",
    accepts: ".jpeg,.jpg,.png,.pdf,.mp3",
    cadenceIndex: 3,
    isCSV: false,
  },
  {
    prefix: "mecanismo_acao",
    label: "Mecanismo de Ação",
    description: "Como o produto age (TP 4)",
    accepts: ".jpeg,.jpg,.jfif,.png,.pdf",
    cadenceIndex: 4,
    isCSV: false,
  },
  {
    prefix: "preco",
    label: "Preço",
    description: "Comparativo de custo (TP 5)",
    accepts: ".jpeg,.jpg,.png,.pdf",
    cadenceIndex: 5,
    isCSV: false,
  },
  {
    prefix: "material_avancado",
    label: "Material Avançado",
    description: "KOL, vídeo médico ou estudo (TP 6)",
    accepts: ".jpeg,.jpg,.png,.pdf,.mp4",
    cadenceIndex: 6,
    isCSV: false,
  },
  {
    prefix: "bula",
    label: "Bula Completa",
    description: "Bula ANVISA completa (obrigatório PDF)",
    accepts: ".pdf",
    cadenceIndex: null,
    isCSV: false,
  },
  {
    prefix: "medicos",
    label: "Base de Médicos",
    description: "CSV com lista de médicos (formato especificado abaixo)",
    accepts: ".csv",
    cadenceIndex: null,
    isCSV: true,
  },
];

const REQUIRED_CSV_COLUMNS = [
  "nome",
  "crm",
  "estado_crm",
  "especialidade",
  "telefone",
  "consent_status",
];
const VALID_UF = new Set([
  "AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT","MS","MG",
  "PA","PB","PR","PE","PI","RJ","RN","RS","RO","RR","SC","SP","SE","TO",
]);

const STATUS_CONFIG: Record<
  SubmissionStatus,
  { label: string; icon: React.ElementType; variant: "default" | "destructive" }
> = {
  collecting: { label: "Aguardando envio",              variant: "default",     icon: Clock },
  submitted:  { label: "Enviado — aguardando o agente", variant: "default",     icon: Clock },
  processing: { label: "Processando materiais...",      variant: "default",     icon: RefreshCw },
  completed:  { label: "Onboarding concluído!",         variant: "default",     icon: CheckCircle },
  failed:     { label: "Falha no processamento",        variant: "destructive", icon: AlertCircle },
};

// ─────────────────────────────────────────────────────────────
// CSV Validator
// ─────────────────────────────────────────────────────────────
function validateDoctorsCsv(csvText: string): string[] {
  const errors: string[] = [];
  const lines = csvText.trim().split(/\r?\n/);
  if (lines.length < 2) return ["Arquivo CSV vazio ou sem linhas de dados."];

  const parseRow = (line: string) =>
    line.split(",").map((c) => c.trim().replace(/^"|"$/g, ""));

  const headers = parseRow(lines[0]).map((h) => h.toLowerCase());
  const missingCols = REQUIRED_CSV_COLUMNS.filter((c) => !headers.includes(c));
  if (missingCols.length > 0) {
    return [`Colunas obrigatórias ausentes: ${missingCols.join(", ")}`];
  }

  const col = (name: string) => headers.indexOf(name);

  for (let i = 1; i < Math.min(lines.length, 11); i++) {
    if (!lines[i].trim()) continue;
    const cols = parseRow(lines[i]);
    const row = i + 1;

    const nome      = cols[col("nome")]           ?? "";
    const telefone  = cols[col("telefone")]        ?? "";
    const crm       = cols[col("crm")]             ?? "";
    const estadoCrm = (cols[col("estado_crm")]     ?? "").toUpperCase();
    const consent   = (cols[col("consent_status")] ?? "").toLowerCase();

    if (!nome)
      errors.push(`Linha ${row}: campo 'nome' vazio`);
    if (!telefone)
      errors.push(`Linha ${row}: campo 'telefone' vazio`);
    else if (!/^\d{12,}$/.test(telefone))
      errors.push(`Linha ${row}: telefone inválido — use DDI+DDD+número só dígitos, mín. 12`);
    if (!/^\d+$/.test(crm))
      errors.push(`Linha ${row}: CRM '${crm}' inválido — apenas dígitos`);
    if (!VALID_UF.has(estadoCrm))
      errors.push(`Linha ${row}: estado_crm '${estadoCrm}' inválido — use UF (ex: SP)`);
    if (!["pending", "opted_in"].includes(consent))
      errors.push(`Linha ${row}: consent_status '${consent}' inválido — use 'pending' ou 'opted_in'`);

    if (errors.length >= 5) {
      errors.push("... (muitos erros — verificar o arquivo completo)");
      break;
    }
  }

  return errors;
}

// ─────────────────────────────────────────────────────────────
// Componente principal
// ─────────────────────────────────────────────────────────────
export default function OnboardingHub() {
  const { clientId, clientName, clientSlug } = useClientContext();
  const queryClient = useQueryClient();

  const [fileMap, setFileMap]         = useState<Record<string, File | null>>({});
  const [csvErrors, setCsvErrors]     = useState<string[]>([]);
  const [uploading, setUploading]     = useState(false);
  const [progress, setProgress]       = useState(0);
  const [uploadError, setUploadError] = useState<string | null>(null);

  // Carregar submission existente
  const { data: submission, isLoading } = useQuery({
    queryKey: ["onboarding-submission", clientId],
    queryFn: async () => {
      const { data } = await supabase
        .from("onboarding_submissions")
        .select("*")
        .eq("client_id", clientId)
        .order("created_at", { ascending: false })
        .limit(1)
        .maybeSingle();
      return data as OnboardingSubmission | null;
    },
    enabled: !!clientId,
  });

  // KB items para exibição pós-envio
  const { data: kbItems } = useQuery({
    queryKey: ["kb-items-onboarding", clientId],
    queryFn: async () => {
      const { data } = await supabase
        .from("knowledge_base_items")
        .select("id, title, type, embedding_status, has_embedding, created_at")
        .eq("client_id", clientId)
        .order("created_at", { ascending: true });
      return data ?? [];
    },
    enabled: !!submission && submission.status !== "collecting",
  });

  // Realtime: atualiza quando o agente muda os status
  useEffect(() => {
    if (!clientId) return;
    const channel = supabase
      .channel(`onboarding-${clientId}`)
      .on("postgres_changes", {
        event: "*",
        schema: "public",
        table: "onboarding_submissions",
        filter: `client_id=eq.${clientId}`,
      }, () => {
        queryClient.invalidateQueries({ queryKey: ["onboarding-submission", clientId] });
      })
      .on("postgres_changes", {
        event: "*",
        schema: "public",
        table: "knowledge_base_items",
        filter: `client_id=eq.${clientId}`,
      }, () => {
        queryClient.invalidateQueries({ queryKey: ["kb-items-onboarding", clientId] });
      })
      .subscribe();
    return () => { supabase.removeChannel(channel); };
  }, [clientId, queryClient]);

  const handleFileChange = useCallback(async (prefix: string, file: File | null) => {
    setFileMap((prev) => ({ ...prev, [prefix]: file }));
    if (prefix === "medicos") {
      if (file) {
        const text = await file.text();
        setCsvErrors(validateDoctorsCsv(text));
      } else {
        setCsvErrors([]);
      }
    }
  }, []);

  const handleSubmit = async () => {
    const filesToUpload = FILE_SLOTS.filter((s) => fileMap[s.prefix]);
    if (filesToUpload.length === 0) {
      setUploadError("Selecione pelo menos um arquivo antes de enviar.");
      return;
    }
    if (csvErrors.length > 0) {
      setUploadError("Corrija os erros no CSV de médicos antes de enviar.");
      return;
    }

    setUploading(true);
    setUploadError(null);
    setProgress(0);

    try {
      const uploadedFiles: UploadedFileRecord[] = [];
      const kbRows: object[] = [];

      // 1. Upload dos arquivos para Storage
      for (let i = 0; i < filesToUpload.length; i++) {
        const slot = filesToUpload[i];
        const file = fileMap[slot.prefix]!;
        const ext = file.name.split(".").pop() ?? "";
        const storagePath = `${clientId}/${slot.prefix}.${ext}`;

        const { error: uploadErr } = await supabase.storage
          .from("client-materials")
          .upload(storagePath, file, { upsert: true });

        if (uploadErr)
          throw new Error(`Erro ao enviar ${slot.label}: ${uploadErr.message}`);

        const record: UploadedFileRecord = {
          prefix: slot.prefix,
          original_name: file.name,
          storage_path: `client-materials/${storagePath}`,
          type: slot.isCSV
            ? "medicos"
            : slot.prefix === "bula"
            ? "bula"
            : "material_promocional",
          cadence_index: slot.cadenceIndex,
        };
        uploadedFiles.push(record);

        if (!slot.isCSV) {
          kbRows.push({
            client_id: clientId,
            title: `${slot.prefix}.${ext}`,
            type: record.type,
            file_url: `client-materials/${storagePath}`,
            embedding_status: "pending",
            has_embedding: false,
          });
        }

        setProgress(Math.round(((i + 1) / filesToUpload.length) * 60));
      }

      // 2. Insert knowledge_base_items
      if (kbRows.length > 0) {
        const { error: kbErr } = await supabase
          .from("knowledge_base_items")
          .insert(kbRows);
        if (kbErr) throw new Error(`Erro ao registrar materiais: ${kbErr.message}`);
      }
      setProgress(72);

      // 3. Insert agent_command
      const fileUrlsPayload = uploadedFiles.reduce(
        (acc, f) => ({ ...acc, [f.prefix]: f.storage_path }),
        {} as Record<string, string>,
      );

      const { data: command, error: cmdErr } = await supabase
        .from("agent_commands")
        .insert({
          client_id: clientId,
          command_type: "run_onboarding",
          payload: {
            slug: clientSlug,
            company_name: clientName,
            file_urls: fileUrlsPayload,
            files_count: uploadedFiles.length,
          },
          status: "pending",
        })
        .select()
        .single();

      if (cmdErr) throw new Error(`Erro ao criar comando: ${cmdErr.message}`);
      setProgress(84);

      // 4. Upsert onboarding_submission
      const subData = {
        client_id: clientId,
        status: "submitted" as SubmissionStatus,
        agent_command_id: command.id,
        files_uploaded: uploadedFiles,
        submitted_at: new Date().toISOString(),
        error_message: null,
        completed_at: null,
      };

      if (submission?.id) {
        await supabase
          .from("onboarding_submissions")
          .update(subData)
          .eq("id", submission.id);
      } else {
        await supabase.from("onboarding_submissions").insert(subData);
      }

      setProgress(100);
      queryClient.invalidateQueries({ queryKey: ["onboarding-submission", clientId] });
      queryClient.invalidateQueries({ queryKey: ["kb-items-onboarding", clientId] });
    } catch (err) {
      setUploadError((err as Error).message);
    } finally {
      setUploading(false);
    }
  };

  const isReadOnly =
    !!submission &&
    ["submitted", "processing", "completed"].includes(submission.status);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-[400px] text-muted-foreground">
        Carregando...
      </div>
    );
  }

  return (
    <TooltipProvider>
      <div className="space-y-6 p-6 max-w-4xl mx-auto">
        <div>
          <h1 className="text-2xl font-bold">Onboarding de Produto</h1>
          <p className="text-muted-foreground mt-1">
            Envie os materiais do produto para configurar o agente Hepia de promoção médica.
          </p>
        </div>

        {submission && <StatusBanner submission={submission} />}

        {uploadError && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>{uploadError}</AlertDescription>
          </Alert>
        )}

        {!isReadOnly && (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {FILE_SLOTS.map((slot) => (
                <FileSlotCard
                  key={slot.prefix}
                  slot={slot}
                  file={fileMap[slot.prefix] ?? null}
                  csvErrors={slot.isCSV ? csvErrors : []}
                  onChange={(f) => handleFileChange(slot.prefix, f)}
                  disabled={uploading}
                />
              ))}
            </div>

            {uploading && (
              <div className="space-y-1.5">
                <Progress value={progress} className="h-2" />
                <p className="text-xs text-muted-foreground text-center">
                  Enviando materiais... {progress}%
                </p>
              </div>
            )}

            <div className="flex flex-col items-end gap-2">
              <Button
                size="lg"
                onClick={handleSubmit}
                disabled={uploading || csvErrors.length > 0}
                className="min-w-[220px]"
              >
                {uploading ? (
                  <>
                    <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
                    Enviando...
                  </>
                ) : (
                  <>
                    <Upload className="mr-2 h-4 w-4" />
                    Enviar Materiais
                  </>
                )}
              </Button>
              <p className="text-xs text-muted-foreground">
                Arquivos renomeados automaticamente para{" "}
                <code className="font-mono bg-muted px-1 rounded">prefixo.extensão</code>
                {" "}(ex: <code className="font-mono bg-muted px-1 rounded">eficacia.pdf</code>).
              </p>
            </div>
          </>
        )}

        {isReadOnly && kbItems && kbItems.length > 0 && (
          <KBItemsStatus items={kbItems} />
        )}
      </div>
    </TooltipProvider>
  );
}

// ─────────────────────────────────────────────────────────────
// StatusBanner
// ─────────────────────────────────────────────────────────────
function StatusBanner({ submission }: { submission: OnboardingSubmission }) {
  const { label, icon: Icon, variant } = STATUS_CONFIG[submission.status];
  const isSpinning = submission.status === "processing";

  return (
    <Alert variant={variant}>
      <Icon className={`h-4 w-4${isSpinning ? " animate-spin" : ""}`} />
      <AlertDescription className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <span className="font-semibold">{label}</span>
          {submission.submitted_at && (
            <span className="ml-2 text-sm opacity-70">
              — enviado em{" "}
              {new Date(submission.submitted_at).toLocaleString("pt-BR", {
                dateStyle: "short",
                timeStyle: "short",
              })}
            </span>
          )}
          {submission.error_message && (
            <div className="mt-1 text-sm">{submission.error_message}</div>
          )}
        </div>
        {submission.status === "failed" && (
          <Badge variant="destructive">Reenvio necessário</Badge>
        )}
        {submission.status === "completed" && (
          <Badge className="bg-green-500/15 text-green-700 border-green-500/30">
            <CheckCircle className="mr-1 h-3 w-3" />
            Concluído
          </Badge>
        )}
      </AlertDescription>
    </Alert>
  );
}

// ─────────────────────────────────────────────────────────────
// FileSlotCard
// ─────────────────────────────────────────────────────────────
interface FileSlotCardProps {
  slot: FileSlotDef;
  file: File | null;
  csvErrors: string[];
  onChange: (file: File | null) => void;
  disabled: boolean;
}

function FileSlotCard({ slot, file, csvErrors, onChange, disabled }: FileSlotCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const hasErrors = csvErrors.length > 0;

  const getIcon = () => {
    if (slot.prefix === "material_avancado") return Film;
    if (slot.prefix === "modo_de_uso")       return Music;
    if (slot.isCSV)                           return FileText;
    return Image;
  };
  const FileIcon = getIcon();

  const standardizedName = file
    ? `${slot.prefix}.${file.name.split(".").pop()}`
    : null;

  return (
    <Card
      className={[
        "transition-all",
        file && !hasErrors ? "border-primary/40 bg-primary/5" : "",
        hasErrors          ? "border-destructive/60"          : "",
      ].filter(Boolean).join(" ")}
    >
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium flex items-center gap-2 flex-wrap">
          {slot.cadenceIndex !== null && (
            <Badge variant="secondary" className="text-xs px-1.5">
              TP {slot.cadenceIndex}
            </Badge>
          )}
          {slot.label}
          <span className="text-destructive text-xs font-normal">*</span>
        </CardTitle>
        <p className="text-xs text-muted-foreground">{slot.description}</p>
      </CardHeader>

      <CardContent className="space-y-2">
        <input
          ref={inputRef}
          type="file"
          accept={slot.accepts}
          className="hidden"
          disabled={disabled}
          onChange={(e) => {
            onChange(e.target.files?.[0] ?? null);
            e.target.value = "";
          }}
        />

        {file ? (
          <div className="flex items-center gap-2 p-2 rounded-md bg-muted">
            <FileIcon className="h-4 w-4 text-primary flex-shrink-0" />
            <div className="flex-1 min-w-0">
              <div className="text-xs font-mono font-semibold text-primary truncate">
                {standardizedName}
              </div>
              <div className="text-xs text-muted-foreground truncate">
                original: {file.name}
              </div>
            </div>
            {!disabled && (
              <button
                onClick={() => onChange(null)}
                className="p-1 rounded hover:text-destructive transition-colors flex-shrink-0"
                title="Remover arquivo"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </div>
        ) : (
          <button
            onClick={() => inputRef.current?.click()}
            disabled={disabled}
            className="w-full flex flex-col items-center gap-1.5 p-4 border-2 border-dashed rounded-md text-muted-foreground hover:border-primary hover:text-primary transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <Upload className="h-5 w-5" />
            <span className="text-xs">Clique para selecionar</span>
            <span className="text-xs opacity-60">{slot.accepts}</span>
          </button>
        )}

        {hasErrors && (
          <div className="space-y-1 pt-1">
            {csvErrors.map((err, i) => (
              <div key={i} className="text-xs text-destructive flex items-start gap-1">
                <AlertCircle className="h-3 w-3 mt-0.5 flex-shrink-0" />
                <span>{err}</span>
              </div>
            ))}
          </div>
        )}

        {slot.isCSV && !file && (
          <div className="text-xs text-muted-foreground space-y-1 pt-1 border-t">
            <div className="font-medium">Colunas obrigatórias:</div>
            <code className="block font-mono bg-muted p-1.5 rounded text-[10px] leading-relaxed break-all">
              nome, crm, estado_crm, especialidade, telefone, consent_status
            </code>
            <ul className="space-y-0.5 list-disc list-inside">
              <li><strong>telefone:</strong> DDI+DDD+número, só dígitos, mín. 12 (ex: 5511999999999)</li>
              <li><strong>consent_status:</strong> <code>pending</code> ou <code>opted_in</code></li>
              <li><strong>estado_crm:</strong> UF maiúscula (ex: SP, RJ)</li>
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────
// KBItemsStatus
// ─────────────────────────────────────────────────────────────
const EMBEDDING_PENDING_TOOLTIP =
  "A geração de embeddings (necessária para RAG) ainda não está implementada. " +
  "Os arquivos foram recebidos com sucesso. O status mudará para 'Concluído' " +
  "quando o pipeline de embeddings for ativado.";

function KBItemsStatus({
  items,
}: {
  items: { id: string; title: string; type: string; embedding_status: string }[];
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">Materiais Registrados</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="divide-y">
          {items.map((item) => (
            <div
              key={item.id}
              className="flex items-center justify-between py-2 text-sm"
            >
              <div className="flex items-center gap-2 min-w-0">
                <FileText className="h-4 w-4 text-muted-foreground flex-shrink-0" />
                <span className="font-medium truncate">{item.title}</span>
                <Badge variant="outline" className="text-xs hidden sm:inline-flex">
                  {item.type}
                </Badge>
              </div>
              <EmbeddingStatusBadge status={item.embedding_status} />
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function EmbeddingStatusBadge({ status }: { status: string }) {
  if (status === "done") {
    return (
      <Badge className="bg-green-500/15 text-green-700 border-green-500/30 text-xs">
        <CheckCircle className="mr-1 h-3 w-3" />
        Concluído
      </Badge>
    );
  }
  if (status === "processing") {
    return (
      <Badge variant="secondary" className="text-xs">
        <RefreshCw className="mr-1 h-3 w-3 animate-spin" />
        Processando
      </Badge>
    );
  }
  if (status === "failed") {
    return <Badge variant="destructive" className="text-xs">Falha</Badge>;
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant="outline" className="text-xs cursor-help border-dashed">
          Pendente
          <HelpCircle className="ml-1 h-3 w-3" />
        </Badge>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs text-xs">
        {EMBEDDING_PENDING_TOOLTIP}
      </TooltipContent>
    </Tooltip>
  );
}
