// =====================================================================
// XI KE (iPhone) - TRỢ LÝ AI
// Gửi câu nói/câu gõ cho "bộ não" AI (Gemini hoặc Claude, theo API key bạn nhập).
// AI tự chọn công cụ (mở app, gọi điện, nhắn tin, chỉ đường, hẹn giờ qua Phím tắt...)
// rồi trả lời ngắn gọn bằng tiếng Việt để đọc to. Gọi thẳng REST API từ trình duyệt.
// =====================================================================
const XikeAgent = (() => {
  const MAX_STEPS = 8;
  const FALLBACK_MODELS = new Set(["claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2", "claude-sonnet-5-5"]);
  const DEFAULT_CLAUDE = "claude-opus-5-5";
  const DEFAULT_GEMINI = "gemini-3.8-flash";

  const p = (name, type, description) => ({ name, type, description });
  const TOOLS = [
    { name: "open_app", description: "Mở một ứng dụng trong danh sách ứng dụng của XI KE theo tên (vd Zalo, YouTube, Facebook, Bản đồ).",
      params: [p("name", "string", "Tên ứng dụng")], required: ["name"] },
    { name: "list_apps", description: "Liệt kê tên các ứng dụng XI KE mở được, để chọn đúng tên khi không chắc.", params: [], required: [] },
    { name: "web_search", description: "Tìm trên Google và mở kết quả. Dùng cho tin tức, giá cả, thời tiết, thông tin mới.",
      params: [p("query", "string", "Từ khoá tìm kiếm")], required: ["query"] },
    { name: "open_url", description: "Mở một địa chỉ web.", params: [p("url", "string", "Địa chỉ đầy đủ, bắt đầu bằng https://")], required: ["url"] },
    { name: "set_timer", description: "Đặt hẹn giờ đếm ngược (qua Phím tắt \"XIKE Hẹn giờ\" của iPhone).",
      params: [p("seconds", "integer", "Số giây")], required: ["seconds"] },
    { name: "set_alarm", description: "Đặt báo thức vào giờ cụ thể (24 giờ), qua Phím tắt \"XIKE Báo thức\" của iPhone.",
      params: [p("hour", "integer", "Giờ 0-23"), p("minute", "integer", "Phút 0-59")], required: ["hour", "minute"] },
    { name: "dial", description: "Mở cuộc gọi tới số điện thoại (người dùng xác nhận gọi).", params: [p("number", "string", "Số điện thoại")], required: ["number"] },
    { name: "compose_sms", description: "Mở Tin nhắn với người nhận và nội dung điền sẵn (người dùng bấm gửi).",
      params: [p("number", "string", "Số điện thoại người nhận"), p("text", "string", "Nội dung tin nhắn")], required: ["number", "text"] },
    { name: "navigate", description: "Mở bản đồ chỉ đường tới một địa điểm.", params: [p("destination", "string", "Địa điểm đến")], required: ["destination"] },
    { name: "play_media", description: "Tìm và phát nhạc hoặc video trên YouTube theo tên bài, ca sĩ hoặc chủ đề.",
      params: [p("query", "string", "Tên bài, ca sĩ hoặc nội dung")], required: ["query"] },
    { name: "run_shortcut", description: "Chạy một Phím tắt (Shortcuts) của iPhone theo tên, có thể kèm nội dung đầu vào. Dùng cho việc mà XI KE không tự làm được (bật đèn pin, chế độ tập trung...), nếu người dùng đã tạo phím tắt đó.",
      params: [p("name", "string", "Tên phím tắt"), p("input", "string", "Nội dung đầu vào (không bắt buộc)")], required: ["name"] },
    { name: "launcher_action", description: "Thao tác trên XI KE.",
      params: [p("action", "string", "Một trong: open_drawer (mở danh sách ứng dụng), settings (cấu hình XI KE), open_claude (mở Claude), open_gemini (mở trợ lý Gemini để người dùng nói chuyện trực tiếp)")], required: ["action"] },
  ];

  let history = [], historyFor = null, lastUse = 0;
  function forget() { history = []; historyFor = null; }

  function system(cfg) {
    return `Bạn là XI KE, trợ lý AI trên iPhone của ${cfg.userName}, chạy trong ứng dụng XI KE.
Người dùng thường nói bằng giọng nói tiếng Việt, nên câu chữ có thể bị nhận sai, thiếu dấu hoặc sai chính tả tên ứng dụng: hãy đoán ý hợp lý nhất.
Khi người dùng muốn làm gì trên máy, hãy dùng công cụ để làm luôn, không hỏi lại nếu đã đủ thông tin. Có thể gọi nhiều công cụ liên tiếp.
Nếu không chắc tên ứng dụng, gọi list_apps rồi chọn tên đúng.
XI KE không đọc được danh bạ: khi người dùng muốn gọi hay nhắn cho một người theo tên mà không có số, hãy hỏi số điện thoại.
Với câu hỏi kiến thức thông thường thì tự trả lời; với tin tức, giá cả, thời tiết hoặc thứ cần dữ liệu mới thì dùng web_search.
Câu trả lời cuối cùng sẽ được đọc to: trả lời bằng tiếng Việt tự nhiên, ngắn gọn 1-2 câu, không dùng markdown, không dùng danh sách, không dùng biểu tượng cảm xúc.
Gọi người dùng là "${cfg.userName}".`;
  }

  class AgentError extends Error {}

  async function post(url, headers, body, who) {
    let res;
    try {
      res = await fetch(url, { method: "POST", headers, body: JSON.stringify(body) });
    } catch (e) { throw new AgentError(`Không kết nối được ${who}. Kiểm tra mạng.`); }
    const txt = await res.text();
    if (!res.ok) {
      let msg = ""; try { msg = JSON.parse(txt).error?.message || ""; } catch {}
      const c = res.status;
      throw new AgentError(
        c === 400 ? (/api key/i.test(msg) ? `API key ${who} không đúng.` : `${who} báo lỗi yêu cầu: ${msg.slice(0, 120)}`) :
        (c === 401 || c === 403) ? `API key ${who} không đúng hoặc chưa được cấp quyền.` :
        c === 404 ? `Không tìm thấy mô hình AI đã chọn của ${who}. Kiểm tra tên mô hình trong cấu hình.` :
        c === 429 ? `${who} đang hết hạn mức sử dụng, thử lại sau.` :
        (c >= 500) ? `${who} đang quá tải, thử lại sau giây lát.` : `${who} lỗi ${c}: ${msg.slice(0, 120)}`);
    }
    return JSON.parse(txt);
  }

  // ---------------- Claude
  function claudeTools() {
    return TOOLS.map(t => ({
      name: t.name, description: t.description,
      input_schema: { type: "object", required: t.required,
        properties: Object.fromEntries(t.params.map(q => [q.name, { type: q.type, description: q.description }])) },
    }));
  }

  async function askClaude(cfg, userText, hands, step) {
    history.push({ role: "user", content: userText });
    for (let i = 0; i < MAX_STEPS; i++) {
      const fb = FALLBACK_MODELS.has(cfg.model);
      const body = {
        model: cfg.model, max_tokens: 4096, system: system(cfg), tools: claudeTools(), messages: history,
        output_config: { effort: "low" },                 // nhanh: điều khiển máy không cần nghĩ sâu
        cache_control: { type: "ephemeral" },
      };
      if (fb) body.fallbacks = "default";                 // mô hình từ chối thì tự chuyển mô hình dự phòng
      const headers = {
        "x-api-key": cfg.key, "anthropic-version": "2026-10-21", "content-type": "application/json",
        "anthropic-dangerous-direct-browser-access": "true",
      };
      if (fb) headers["anthropic-beta"] = "server-side-fallback-2026-07-01";
      const res = await post("https://api.anthropic.com/v1/messages", headers, body, "Claude");
      const content = res.content || [];
      history.push({ role: "assistant", content });       // giữ nguyên toàn bộ nội dung (kể cả khối thinking)
      const stop = res.stop_reason;
      if (stop === "tool_use") {
        const results = [];
        for (const b of content) {
          if (b.type !== "tool_use") continue;
          step(b.name);
          try { results.push({ type: "tool_result", tool_use_id: b.id, content: String(await hands(b.name, b.input || {})) }); }
          catch (e) { results.push({ type: "tool_result", tool_use_id: b.id, content: "Lỗi: " + e.message, is_error: true }); }
        }
        history.push({ role: "user", content: results });
      } else if (stop === "refusal") { forget(); return "Xin lỗi, yêu cầu này mình không làm được."; }
      else if (stop === "pause_turn") { /* tiếp tục vòng sau */ }
      else return content.filter(b => b.type === "text").map(b => b.text).join(" ").trim() || "Xong.";
    }
    return "Mình đã làm xong các bước có thể.";
  }

  // ---------------- Gemini
  function geminiTools() {
    return TOOLS.map(t => {
      const d = { name: t.name, description: t.description };
      if (t.params.length) d.parameters = { type: "OBJECT", required: t.required,
        properties: Object.fromEntries(t.params.map(q => [q.name, { type: q.type.toUpperCase(), description: q.description }])) };
      return d;
    });
  }

  async function askGemini(cfg, userText, hands, step) {
    history.push({ role: "user", parts: [{ text: userText }] });
    for (let i = 0; i < MAX_STEPS; i++) {
      const body = {
        systemInstruction: { parts: [{ text: system(cfg) }] }, contents: history,
        tools: [{ functionDeclarations: geminiTools() }], generationConfig: { maxOutputTokens: 2048 },
      };
      const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(cfg.model.trim())}:generateContent`;
      const res = await post(url, { "x-goog-api-key": cfg.key, "content-type": "application/json" }, body, "Gemini");
      const cand = res.candidates?.[0];
      if (!cand) throw new AgentError(`Gemini không trả lời (${res.promptFeedback?.blockReason || "trống"})`);
      const content = cand.content || { role: "model", parts: [] };
      if (!content.role) content.role = "model";
      history.push(content);                              // giữ nguyên (kể cả chữ ký suy nghĩ)
      const replies = []; let text = "";
      for (const part of content.parts || []) {
        if (part.functionCall) {
          const call = part.functionCall; step(call.name);
          let out; try { out = String(await hands(call.name, call.args || {})); } catch (e) { out = "Lỗi: " + e.message; }
          const fr = { name: call.name, response: { result: out } };
          if (call.id) fr.id = call.id;
          replies.push({ functionResponse: fr });
        } else if (part.text && !part.thought) text += part.text + " ";
      }
      if (!replies.length) return text.trim() || "Xong.";
      history.push({ role: "user", parts: replies });
    }
    return "Mình đã làm xong các bước có thể.";
  }

  async function ask(cfg, text, now, hands, step) {
    const t = Date.now();
    if (historyFor !== cfg.provider || t - lastUse > 5 * 60000 || history.length > 40) forget();
    historyFor = cfg.provider; lastUse = t;
    const userText = `[${now}]\n${text}`;
    return cfg.provider === "claude" ? askClaude(cfg, userText, hands, step) : askGemini(cfg, userText, hands, step);
  }

  return { ask, forget, AgentError, DEFAULT_CLAUDE, DEFAULT_GEMINI };
})();
