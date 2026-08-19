"use client";

import {
  ArrowLeft,
  CheckCircle2,
  Cpu,
  Database,
  Eye,
  EyeOff,
  KeyRound,
  Layers3,
  LoaderCircle,
  LockKeyhole,
  RotateCcw,
  Save,
  Server,
  ShieldCheck,
  SlidersHorizontal,
  TestTube2,
  X,
} from "lucide-react";
import Link from "next/link";
import { FormEvent, useEffect, useMemo, useState } from "react";

import { modelApi } from "@/lib/api";
import type { ConnectionTestResult, ModelSettings, ModelSettingsUpdate } from "@/lib/types";

type ComponentName = ConnectionTestResult["component"];
type SecretName = "model" | "embedding" | "reranker";

const DEFAULT_FORM: ModelSettingsUpdate = {
  model_base_url: "https://api.deepseek.com",
  model_id: "deepseek-v4-flash",
  model_api_key: null,
  embedding_base_url: "https://api.siliconflow.cn/v1/embeddings",
  embedding_api_key: null,
  embedding_model_id: "BAAI/bge-m3",
  embedding_dimensions: 1024,
  embedding_send_dimensions: false,
  reranker_base_url: "https://api.siliconflow.cn/v1/rerank",
  reranker_api_key: null,
  reranker_model_id: "BAAI/bge-reranker-v2-m3",
  retrieval_candidates: 12,
  reranker_top_n: 6,
  chunk_size: 1400,
};

const CONFIG_KEYS = [
  "model_base_url",
  "model_id",
  "embedding_base_url",
  "embedding_model_id",
  "embedding_dimensions",
  "embedding_send_dimensions",
  "reranker_base_url",
  "reranker_model_id",
  "retrieval_candidates",
  "reranker_top_n",
  "chunk_size",
] as const;

function settingsToForm(settings: ModelSettings): ModelSettingsUpdate {
  return {
    model_base_url: settings.model_base_url,
    model_id: settings.model_id,
    model_api_key: null,
    embedding_base_url: settings.embedding_base_url,
    embedding_api_key: null,
    embedding_model_id: settings.embedding_model_id,
    embedding_dimensions: settings.embedding_dimensions,
    embedding_send_dimensions: settings.embedding_send_dimensions,
    reranker_base_url: settings.reranker_base_url,
    reranker_api_key: null,
    reranker_model_id: settings.reranker_model_id,
    retrieval_candidates: settings.retrieval_candidates,
    reranker_top_n: settings.reranker_top_n,
    chunk_size: settings.chunk_size,
  };
}

export function ModelSettingsPage() {
  const [saved, setSaved] = useState<ModelSettings | null>(null);
  const [form, setForm] = useState(DEFAULT_FORM);
  const [secrets, setSecrets] = useState<Record<SecretName, string>>({ model: "", embedding: "", reranker: "" });
  const [visible, setVisible] = useState<Record<SecretName, boolean>>({ model: false, embedding: false, reranker: false });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState<ComponentName | null>(null);
  const [results, setResults] = useState<Partial<Record<ComponentName, ConnectionTestResult>>>({});
  const [notice, setNotice] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    modelApi
      .getSettings()
      .then((settings) => {
        if (!active) return;
        setSaved(settings);
        setForm(settingsToForm(settings));
      })
      .catch((reason: unknown) => {
        if (active) setNotice({ kind: "error", text: reason instanceof Error ? reason.message : "读取配置失败" });
      })
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, []);

  const dirty = useMemo(() => {
    const secretsChanged = Object.values(secrets).some((value) => Boolean(value.trim()));
    if (!saved) {
      return CONFIG_KEYS.some((key) => form[key] !== DEFAULT_FORM[key]) || secretsChanged;
    }
    return CONFIG_KEYS.some((key) => form[key] !== saved[key]) || secretsChanged;
  }, [form, saved, secrets]);

  function setSecret(name: SecretName, value: string) {
    setSecrets((current) => ({ ...current, [name]: value }));
  }

  function secretField(name: SecretName, configured: boolean) {
    return (
      <div>
        <KeyRound />
        <input
          type={visible[name] ? "text" : "password"}
          value={secrets[name]}
          onChange={(event) => setSecret(name, event.target.value)}
          placeholder={configured ? "已配置；留空保持不变" : "输入 API Key；本地免鉴权服务可留空"}
          autoComplete="off"
        />
        <button
          type="button"
          onClick={() => setVisible((current) => ({ ...current, [name]: !current[name] }))}
          aria-label={`切换${name}密钥可见性`}
        >
          {visible[name] ? <EyeOff /> : <Eye />}
        </button>
      </div>
    );
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setNotice(null);
    setResults({});
    try {
      const next = await modelApi.saveSettings({
        ...form,
        model_api_key: secrets.model.trim() || null,
        embedding_api_key: secrets.embedding.trim() || null,
        reranker_api_key: secrets.reranker.trim() || null,
      });
      setSaved(next);
      setForm(settingsToForm(next));
      setSecrets({ model: "", embedding: "", reranker: "" });
      setNotice({ kind: "success", text: "模型、LanceDB 检索参数与凭据已保存并应用。" });
    } catch (reason) {
      setNotice({ kind: "error", text: reason instanceof Error ? reason.message : "保存失败" });
    } finally {
      setSaving(false);
    }
  }

  async function testConnection(component: ComponentName) {
    setTesting(component);
    setNotice(null);
    try {
      const result = await modelApi.testConnection(component);
      setResults((current) => ({ ...current, [component]: result }));
    } catch (reason) {
      setNotice({ kind: "error", text: reason instanceof Error ? reason.message : "连接测试失败" });
    } finally {
      setTesting(null);
    }
  }

  function reset() {
    if (!saved) return;
    setForm(settingsToForm(saved));
    setSecrets({ model: "", embedding: "", reranker: "" });
    setNotice(null);
    setResults({});
  }

  function testButton(component: ComponentName, label: string) {
    const result = results[component];
    return (
      <div className="provider-test">
        {result && <span className="provider-status"><CheckCircle2 /> {result.message} · {result.latency_ms} ms</span>}
        <button type="button" onClick={() => void testConnection(component)} disabled={dirty || Boolean(testing)}>
          {testing === component ? <LoaderCircle className="spin" /> : <TestTube2 />} {label}
        </button>
      </div>
    );
  }

  if (loading) {
    return <main className="settings-loading"><LoaderCircle className="spin" /> 正在读取运行时配置</main>;
  }

  return (
    <main className="settings-shell">
      <header className="settings-header">
        <Link href="/"><ArrowLeft /> 返回工作台</Link>
        <div><span className="eyebrow">RUNTIME CONFIGURATION</span><h1>模型与知识检索</h1></div>
      </header>

      {notice && (
        <div className={`settings-notice settings-notice--${notice.kind}`} role="alert">
          {notice.kind === "success" ? <CheckCircle2 /> : <X />}
          <span>{notice.text}</span>
          <button type="button" onClick={() => setNotice(null)}><X /></button>
        </div>
      )}

      {saved?.embedding_locked && (
        <div className="settings-warning" role="status">
          <LockKeyhole />
          <span>当前 {saved.attachment_count} 份资料已有向量。Embedding 地址、模型和维度已锁定；移除全部项目资料后才能修改，避免 LanceDB 混入不兼容向量。</span>
        </div>
      )}

      <form className="settings-form" onSubmit={save}>
        <div className="settings-grid">
          <section className="settings-card">
            <div className="settings-intro">
              <div className="settings-icon"><Cpu /></div>
              <div><h2>主对话模型</h2><p>用于 Agent 推理与专利撰写，兼容 OpenAI Chat Completions。</p></div>
            </div>
            <label className="settings-field"><span>模型名称</span><div><Cpu /><input value={form.model_id} onChange={(event) => setForm((current) => ({ ...current, model_id: event.target.value }))} required /></div></label>
            <label className="settings-field"><span>API Base URL</span><div><Server /><input type="url" value={form.model_base_url} onChange={(event) => setForm((current) => ({ ...current, model_base_url: event.target.value }))} required /></div></label>
            <label className="settings-field"><span>API Key</span>{secretField("model", Boolean(saved?.credentials.model))}</label>
            {testButton("main_model", "测试主模型")}
          </section>

          <section className="settings-card">
            <div className="settings-intro">
              <div className="settings-icon"><Database /></div>
              <div><h2>Embedding · {saved?.vector_db ?? "LanceDB"}</h2><p>默认参考 zhizhou-rag，使用 BAAI/bge-m3 生成项目隔离向量。</p></div>
            </div>
            <label className="settings-field"><span>Embedding 模型</span><div><Layers3 /><input value={form.embedding_model_id} disabled={saved?.embedding_locked} onChange={(event) => setForm((current) => ({ ...current, embedding_model_id: event.target.value }))} required /></div></label>
            <label className="settings-field"><span>完整 Embeddings Endpoint</span><div><Server /><input type="url" value={form.embedding_base_url} disabled={saved?.embedding_locked} onChange={(event) => setForm((current) => ({ ...current, embedding_base_url: event.target.value }))} required /></div></label>
            <div className="settings-split">
              <label className="settings-field"><span>向量维度</span><div><SlidersHorizontal /><input type="number" min={1} max={8192} value={form.embedding_dimensions} disabled={saved?.embedding_locked} onChange={(event) => setForm((current) => ({ ...current, embedding_dimensions: Number(event.target.value) }))} required /></div></label>
              <label className="settings-check"><input type="checkbox" checked={form.embedding_send_dimensions} disabled={saved?.embedding_locked} onChange={(event) => setForm((current) => ({ ...current, embedding_send_dimensions: event.target.checked }))} /><span>请求中发送 dimensions</span></label>
            </div>
            <label className="settings-field"><span>API Key</span>{secretField("embedding", Boolean(saved?.credentials.embedding))}</label>
            {testButton("embedding", "测试 Embedding")}
          </section>

          <section className="settings-card">
            <div className="settings-intro">
              <div className="settings-icon"><Layers3 /></div>
              <div><h2>Reranker</h2><p>对 LanceDB 初始召回结果重排，默认 BAAI/bge-reranker-v2-m3。</p></div>
            </div>
            <label className="settings-field"><span>Reranker 模型</span><div><Layers3 /><input value={form.reranker_model_id} onChange={(event) => setForm((current) => ({ ...current, reranker_model_id: event.target.value }))} required /></div></label>
            <label className="settings-field"><span>完整 Rerank Endpoint</span><div><Server /><input type="url" value={form.reranker_base_url} onChange={(event) => setForm((current) => ({ ...current, reranker_base_url: event.target.value }))} required /></div></label>
            <label className="settings-field"><span>API Key</span>{secretField("reranker", Boolean(saved?.credentials.reranker))}</label>
            {testButton("reranker", "测试 Reranker")}
          </section>

          <section className="settings-card">
            <div className="settings-intro">
              <div className="settings-icon"><SlidersHorizontal /></div>
              <div><h2>检索参数</h2><p>先从 LanceDB 召回候选，再由 Reranker 保留最相关片段。</p></div>
            </div>
            <div className="settings-card-grid">
              <label className="settings-field"><span>初始召回数量</span><div><Database /><input type="number" min={1} max={100} value={form.retrieval_candidates} onChange={(event) => setForm((current) => ({ ...current, retrieval_candidates: Number(event.target.value) }))} required /></div></label>
              <label className="settings-field"><span>重排保留数量</span><div><Layers3 /><input type="number" min={1} max={50} value={form.reranker_top_n} onChange={(event) => setForm((current) => ({ ...current, reranker_top_n: Number(event.target.value) }))} required /></div></label>
              <label className="settings-field"><span>分块字符数</span><div><SlidersHorizontal /><input type="number" min={300} max={6000} value={form.chunk_size} onChange={(event) => setForm((current) => ({ ...current, chunk_size: Number(event.target.value) }))} required /></div></label>
            </div>
            <p className="settings-help">重排保留数量不得大于初始召回数量。修改分块大小只影响后续新建或重建的索引。</p>
          </section>
        </div>

        <div className="settings-security"><ShieldCheck /><span>三个凭据分别保存到后端本机 0600 配置文件；浏览器响应只返回“是否已配置”，不会回传密钥。</span></div>
        <div className="settings-actions">
          <button type="button" onClick={reset} disabled={!dirty || saving}><RotateCcw /> 撤销</button>
          <button className="save-settings" type="submit" disabled={!dirty || saving}>{saving ? <LoaderCircle className="spin" /> : <Save />} 保存并应用</button>
        </div>
      </form>
    </main>
  );
}
