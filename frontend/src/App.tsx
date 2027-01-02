import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AudioLines, Check, ChevronRight, CircleAlert, Clapperboard, Clock3,
  CloudUpload, Download, FileVideo2, Film, FolderOpen, Languages, LoaderCircle,
  Mic2, Play, RefreshCw, Save, Settings2, ShieldCheck, Sparkles, Subtitles,
  Users, WandSparkles, X
} from "lucide-react";
import { api } from "./api";
import type { Health, Project, Segment } from "./types";

type Draft = Pick<Segment, "speaker_id" | "translated_text">;

function formatDuration(value?: number | null): string {
  if (!value) return "—";
  const seconds = Math.floor(value);
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

function formatTime(value: number): string {
  const minutes = Math.floor(value / 60);
  const seconds = value % 60;
  return String(minutes).padStart(2, "0") + ":" + seconds.toFixed(1).padStart(4, "0");
}

function statusLabel(status: Project["status"]): string {
  const labels: Record<Project["status"], string> = {
    uploaded: "Yüklendi",
    queued: "Sırada",
    processing: "Analiz ediliyor",
    ready: "İncelemeye hazır",
    rendering: "Dublaj hazırlanıyor",
    completed: "Tamamlandı",
    failed: "Hata"
  };
  return labels[status] || status;
}

export default function App() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [segments, setSegments] = useState<Segment[]>([]);
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [health, setHealth] = useState<Health | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [sourceLanguage, setSourceLanguage] = useState("en");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [notice, setNotice] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const isRunning = project ? ["queued", "processing", "rendering"].includes(project.status) : false;
  const canReview = project ? ["ready", "failed", "completed"].includes(project.status) : false;
  const dirtyCount = useMemo(() => Object.keys(drafts).length, [drafts]);

  const refreshProjects = useCallback(async () => {
    try {
      const rows = await api.projects();
      setProjects(rows);
      setProject((current) => current ? rows.find((row) => row.id === current.id) || current : rows[0] || null);
    } catch (error) {
      setNotice({ type: "error", text: error instanceof Error ? error.message : "Projeler yüklenemedi." });
    }
  }, []);

  const loadProject = useCallback(async (id: string) => {
    try {
      const [projectRow, segmentRows] = await Promise.all([api.project(id), api.segments(id)]);
      setProject(projectRow);
      setSegments(segmentRows);
      setDrafts({});
    } catch (error) {
      setNotice({ type: "error", text: error instanceof Error ? error.message : "Proje yüklenemedi." });
    }
  }, []);

  useEffect(() => {
    void refreshProjects();
    const refreshHealth = () => {
      void api.health().then(setHealth).catch(() => setHealth(null));
    };
    refreshHealth();
    const timer = window.setInterval(refreshHealth, 15000);
    return () => window.clearInterval(timer);
  }, [refreshProjects]);

  useEffect(() => {
    if (!project?.id || !isRunning) return;
    const timer = window.setInterval(() => {
      void loadProject(project.id);
      void refreshProjects();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [project?.id, isRunning, loadProject, refreshProjects]);

  useEffect(() => {
    if (project?.id && ["ready", "completed"].includes(project.status)) {
      void api.segments(project.id).then(setSegments).catch(() => undefined);
    }
  }, [project?.id, project?.status]);

  async function handleUpload() {
    if (!file) {
      setNotice({ type: "error", text: "Önce bir video dosyası seç." });
      return;
    }
    if (!consent) {
      setNotice({ type: "error", text: "Sesleri kullanma ve klonlama hakkına sahip olduğunu onaylamalısın." });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const created = await api.upload(file, consent, sourceLanguage);
      setFile(null);
      setProject(created);
      setSegments([]);
      setDrafts({});
      await refreshProjects();
      setNotice({ type: "success", text: "Video projeye eklendi. Analize başlayabilirsin." });
    } catch (error) {
      setNotice({ type: "error", text: error instanceof Error ? error.message : "Video yüklenemedi." });
    } finally {
      setBusy(false);
    }
  }

  async function handleAnalyze() {
    if (!project) return;
    setBusy(true);
    setNotice(null);
    try {
      const updated = await api.analyze(project.id);
      setProject(updated);
      await refreshProjects();
    } catch (error) {
      setNotice({ type: "error", text: error instanceof Error ? error.message : "Analiz başlatılamadı." });
    } finally {
      setBusy(false);
    }
  }

  async function handleDub() {
    if (!project) return;
    if (dirtyCount > 0) {
      setNotice({ type: "error", text: "Önce çevirdiğin satırları kaydet." });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const updated = await api.dub(project.id);
      setProject(updated);
      await refreshProjects();
    } catch (error) {
      setNotice({ type: "error", text: error instanceof Error ? error.message : "Dublaj başlatılamadı." });
    } finally {
      setBusy(false);
    }
  }

  function changeDraft(segment: Segment, patch: Partial<Draft>) {
    setDrafts((current) => ({
      ...current,
      [segment.id]: {
        speaker_id: current[segment.id]?.speaker_id ?? segment.speaker_id,
        translated_text: current[segment.id]?.translated_text ?? segment.translated_text,
        ...patch
      }
    }));
  }

  async function saveSegment(segment: Segment) {
    if (!project) return;
    const draft = drafts[segment.id];
    if (!draft) return;
    setSavingId(segment.id);
    try {
      const saved = await api.updateSegment(project.id, segment.id, draft);
      setSegments((current) => current.map((item) => item.id === saved.id ? saved : item));
      setDrafts((current) => {
        const next = { ...current };
        delete next[segment.id];
        return next;
      });
      setNotice({ type: "success", text: "Satır kaydedildi." });
    } catch (error) {
      setNotice({ type: "error", text: error instanceof Error ? error.message : "Satır kaydedilemedi." });
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><AudioLines size={22} /></div>
          <div><strong>ZUNO <span>DUB</span></strong><small>AI DUBBING STUDIO</small></div>
        </div>
        <div className="sidebar-label">ÇALIŞMA ALANI</div>
        <button className="nav-item active"><Clapperboard size={17} /> Stüdyo <span className="nav-dot" /></button>
        <button className="nav-item" onClick={() => void refreshProjects()}><FolderOpen size={17} /> Projeler</button>
        <div className="sidebar-section-head"><span>SON PROJELER</span><span className="count">{projects.length}</span></div>
        <div className="project-list">
          {projects.map((row) => (
            <button key={row.id} className={"project-nav " + (project?.id === row.id ? "selected" : "")} onClick={() => void loadProject(row.id)}>
              <span className="project-mini"><FileVideo2 size={16} /></span>
              <span className="project-nav-text"><strong>{row.filename}</strong><small>{statusLabel(row.status)}</small></span>
            </button>
          ))}
          {projects.length === 0 && <p className="empty-mini">Henüz proje yok.</p>}
        </div>
        <div className="sidebar-bottom">
          <div className="engine-card">
            <div className="engine-head"><span className="live-dot" /> SİSTEM DURUMU</div>
            <div className="engine-line"><span>API</span><strong>Bağlı</strong></div>
            <div className="engine-line"><span>Redis worker</span><strong className={health?.redis ? "healthy" : "warning"}>{health?.redis ? "Hazır" : "Kapalı"}</strong></div>
            <div className="engine-line"><span>FFmpeg</span><strong className={health?.ffmpeg ? "healthy" : "warning"}>{health?.ffmpeg ? "Hazır" : "Bulunamadı"}</strong></div>
          </div>
          <div className="sidebar-footer"><Settings2 size={15} /> Yerel AI çalışma alanı <span>v0.1.0</span></div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">ZUNO DUB <ChevronRight size={14} /> <span>Stüdyo</span></div>
          <div className="topbar-right"><span className="secure-label"><ShieldCheck size={15} /> Dosyaların kendi sunucunda</span><div className="avatar">Z</div></div>
        </header>

        <div className="content-wrap">
          <section className="welcome-row">
            <div>
              <div className="eyebrow"><Sparkles size={14} /> YAPAY ZEKÂ DUBLAJ STÜDYOSU</div>
              <h1>Videona Türkçe bir ses ver.</h1>
              <p>Konuşmaları ayır, çevirileri düzenle ve karakter sesleriyle yeniden seslendir.</p>
            </div>
            <div className="target-chip"><Languages size={16} /><span>İngilizce</span><ChevronRight size={14} /><strong>Türkçe</strong></div>
          </section>

          {notice && (
            <div className={"notice " + notice.type}>
              {notice.type === "error" ? <CircleAlert size={17} /> : <Check size={17} />}
              <span>{notice.text}</span>
              <button onClick={() => setNotice(null)} aria-label="Bildirimi kapat"><X size={16} /></button>
            </div>
          )}

          <section className="workspace-grid">
            <div className="main-column">
              <div className="panel upload-panel">
                <div className="panel-title-row">
                  <div className="step-icon"><CloudUpload size={19} /></div>
                  <div><h2>Yeni video projesi</h2><p>Kaynak videonu yükle ve proje oluştur.</p></div>
                  <span className="step-number">01 / 03</span>
                </div>
                <label className={"dropzone " + (file ? "has-file" : "")} onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = "copy"; }} onDrop={(event) => { event.preventDefault(); const dropped = event.dataTransfer.files?.[0]; if (dropped) setFile(dropped); }}>
                  <input type="file" accept="video/mp4,video/quicktime,video/x-matroska,video/webm,video/x-msvideo,.mkv" onChange={(event) => setFile(event.target.files?.[0] || null)} />
                  <div className="upload-symbol"><CloudUpload size={25} /></div>
                  {file ? <><strong>{file.name}</strong><span>{(file.size / (1024 * 1024)).toFixed(1)} MB · Yüklemeye hazır</span></> : <><strong>Videonu buraya bırak veya dosya seç</strong><span>MP4, MKV, MOV, WEBM, AVI · Sunucu sınırı .env dosyasından ayarlanır</span></>}
                  <span className="choose-file">{file ? "Dosyayı değiştir" : "Dosya seç"}</span>
                </label>
                <div className="upload-options">
                  <label className="field-label">Kaynak konuşma dili
                    <select value={sourceLanguage} onChange={(event) => setSourceLanguage(event.target.value)}><option value="en">İngilizce</option></select>
                  </label>
                  <div className="language-output"><span>Çıktı dili</span><strong><Languages size={15} /> Türkçe</strong></div>
                </div>
                <label className="consent-line">
                  <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
                  <span>Bu videoyu ve içindeki sesleri kullanma/işleme hakkım olduğunu, gerçek kişilerin seslerini yalnızca izinli veya hukuken yetkili olduğum durumlarda klonlayacağımı onaylıyorum.</span>
                </label>
                <div className="panel-actions">
                  <span className="micro-note"><ShieldCheck size={14} /> Dosyalar varsayılan olarak kendi depolamana yazılır.</span>
                  <button className="primary-button" onClick={() => void handleUpload()} disabled={!file || !consent || busy}>
                    {busy ? <LoaderCircle className="spin" size={17} /> : <CloudUpload size={17} />} Proje oluştur
                  </button>
                </div>
              </div>

              {project && (
                <div className="panel project-panel">
                  <div className="panel-title-row">
                    <div className="step-icon"><Film size={19} /></div>
                    <div className="project-heading"><h2>{project.filename}</h2><p>{formatDuration(project.duration_seconds)} · {statusLabel(project.status)}</p></div>
                    <span className={"status-pill " + project.status}>{statusLabel(project.status)}</span>
                  </div>
                  <div className="progress-section">
                    <div className="progress-caption"><span>{project.stage}</span><strong>{project.progress}%</strong></div>
                    <div className="progress-track"><div className="progress-fill" style={{ width: Math.max(0, Math.min(100, project.progress)) + "%" }} /></div>
                  </div>
                  {project.error_message && <div className="error-detail"><CircleAlert size={16} /><span>{project.error_message}</span></div>}
                  <div className="pipeline">
                    <div className={"pipeline-step " + (["processing", "ready", "rendering", "completed"].includes(project.status) ? "done" : "")}><span>1</span><div><strong>Konuşma analizi</strong><small>WhisperX · zaman damgaları</small></div></div>
                    <div className={"pipeline-step " + (["ready", "rendering", "completed"].includes(project.status) ? "done" : "")}><span>2</span><div><strong>Türkçe çeviri</strong><small>OPUS-MT · satır satır inceleme</small></div></div>
                    <div className={"pipeline-step " + (project.status === "completed" ? "done" : "")}><span>3</span><div><strong>Ses üretimi ve MP4</strong><small>{health?.tts_provider === "chatterbox" ? "Chatterbox V3 · FFmpeg" : health?.tts_provider === "voxcpm2" ? "VoxCPM2 · Açık model · FFmpeg" : "XTTS-v2 · FFmpeg"}</small></div></div>
                  </div>
                  <div className="panel-actions project-actions">
                    <span className="micro-note"><Clock3 size={14} /> Uzun videolar GPU gücüne göre zaman alabilir.</span>
                    {project.status === "completed" && <a className="primary-button link-button" href={api.downloadUrl(project.id)}><Download size={17} /> Türkçe MP4 indir</a>}
                    {["uploaded", "failed"].includes(project.status) && <button className="primary-button" onClick={() => void handleAnalyze()} disabled={busy}><WandSparkles size={17} /> Analizi başlat</button>}
                    {project.status === "ready" && <button className="primary-button" onClick={() => void handleDub()} disabled={busy || dirtyCount > 0}><Play size={17} /> Türkçe dublajı oluştur</button>}
                    {isRunning && <span className="running-label"><LoaderCircle className="spin" size={16} /> İşleniyor</span>}
                  </div>
                </div>
              )}

              {project && canReview && segments.length > 0 && (
                <div className="panel transcript-panel">
                  <div className="panel-title-row">
                    <div className="step-icon"><Subtitles size={19} /></div>
                    <div><h2>Konuşma ve çeviri düzenleyici</h2><p>{segments.length} konuşma satırı · Her satırı kontrol et</p></div>
                    <span className="step-number">02 / 03</span>
                  </div>
                  <div className="transcript-head"><span>ZAMAN / KARAKTER</span><span>ORİJİNAL KONUŞMA</span><span>TÜRKÇE DUBLAJ METNİ</span><span /></div>
                  <div className="segment-list">
                    {segments.map((segment) => {
                      const draft = drafts[segment.id];
                      return (
                        <div className="segment-row" key={segment.id}>
                          <div className="segment-meta">
                            <strong>{formatTime(segment.start)}</strong>
                            <select aria-label="Karakter" value={draft?.speaker_id ?? segment.speaker_id} onChange={(event) => changeDraft(segment, { speaker_id: event.target.value })}>
                              {Array.from(new Set(segments.map((item) => item.speaker_id))).map((speaker) => <option key={speaker} value={speaker}>{speaker.replace("speaker_", "Karakter ")}</option>)}
                            </select>
                          </div>
                          <p className="original-copy">{segment.original_text}</p>
                          <textarea aria-label="Türkçe çeviri" value={draft?.translated_text ?? segment.translated_text} onChange={(event) => changeDraft(segment, { translated_text: event.target.value })} rows={2} />
                          <button className="save-icon" title="Satırı kaydet" onClick={() => void saveSegment(segment)} disabled={!draft || savingId === segment.id}>
                            {savingId === segment.id ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
                          </button>
                        </div>
                      );
                    })}
                  </div>
                  <div className="review-footer">
                    <span>{dirtyCount ? dirtyCount + " kaydedilmemiş değişiklik" : "Çeviriler düzenlenebilir ve kaydedilir."}</span>
                    <button className="text-button" onClick={() => setDrafts({})} disabled={dirtyCount === 0}>Değişiklikleri geri al</button>
                  </div>
                </div>
              )}
            </div>

            <aside className="right-column">
              <div className="panel info-panel">
                <div className="info-panel-top"><div className="info-icon"><Mic2 size={18} /></div><span>SES MOTORU</span><span className="local-tag">LOCAL</span></div>
                <h3>Karaktere özel ses profili</h3>
                <p>WhisperX konuşmacıları ayırır. Sunucuda seçili motor, her karakterin referans sesini Türkçe dublaj için kullanır.</p>
                <div className="info-divider" />
                <div className="feature-row"><Users size={16} /><span>Çoklu konuşmacı ayrımı</span><span className="feature-state">{health?.diarization ? "Etkin" : "Kapalı"}</span></div>
                <div className="feature-row"><AudioLines size={16} /><span>Çapraz dil ses klonlama</span><span className="feature-state">{health?.tts_provider === "chatterbox" ? "Chatterbox V3" : health?.tts_provider === "voxcpm2" ? "VoxCPM2" : "XTTS-v2"}</span></div>
                <div className="feature-row"><Sparkles size={16} /><span>Duygu ve ton aktarımı</span><span className="feature-state">{health?.tts_provider === "chatterbox" ? "Ayarlanabilir" : "Sınırlı"}</span></div>
                {health?.tts_provider === "chatterbox" ? <div className="feature-row"><ShieldCheck size={16} /><span>Chatterbox servisi</span><span className={"feature-state " + (health.chatterbox_ready ? "healthy" : "warning")}>{health.chatterbox_ready ? "Hazır" : "Kapalı"}</span></div> : health?.tts_provider === "voxcpm2" ? <div className="feature-row"><ShieldCheck size={16} /><span>Model lisansı</span><span className="feature-state healthy">Apache-2.0</span></div> : <div className="feature-row"><ShieldCheck size={16} /><span>XTTS model lisansı</span><span className={"feature-state " + (health?.xtts_terms_accepted ? "healthy" : "warning")}>{health?.xtts_terms_accepted ? "Onaylandı" : "Onay gerekli"}</span></div>}
              </div>
              <div className="panel how-panel">
                <div className="how-title"><WandSparkles size={17} /><h3>İş akışı</h3></div>
                <div className="how-step"><span>01</span><div><strong>Yükle ve analiz et</strong><p>Konuşma satırları ve zamanları çıkarılır.</p></div></div>
                <div className="how-step"><span>02</span><div><strong>Kontrol et ve düzelt</strong><p>Karakter atamalarını ve Türkçe metinleri gözden geçir.</p></div></div>
                <div className="how-step"><span>03</span><div><strong>Dublajı dışa aktar</strong><p>Sesleri zaman çizelgesine yerleştirip MP4 oluştur.</p></div></div>
              </div>
              <div className="license-note"><ShieldCheck size={16} /><p><strong>Ses izni ve model bilgisi</strong>Yalnızca izinli referans sesleri kullan. VoxCPM2 Apache-2.0 lisanslı açık bir seçenektir; XTTS için Coqui Public Model License geçerlidir. Chatterbox V3 arşivlenmiş deneysel bir modeldir.</p></div>
            </aside>
          </section>
          <footer className="page-footer"><span>ZUNO DUB <span className="footer-sep">/</span> v0.1.0</span><span><RefreshCw size={13} /> Yerel işleme · Model ağırlıkları ilk çalıştırmada indirilir</span></footer>
        </div>
      </main>
    </div>
  );
}
