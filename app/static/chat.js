(() => {
  const panel = document.createElement("section");
  panel.className = "chat-panel";
  panel.id = "sgn-chat-panel";
  panel.setAttribute("aria-label", "Ask Kaki neighbourhood assistant");
  panel.innerHTML = `
    <div class="chat-panel__header"><h2>Ask Kaki</h2><button type="button" data-chat-close>Close</button></div>
    <div class="chat-panel__messages" role="log" aria-live="polite">
      <div class="chat-message">Ask a question about Town Council services. Kaki uses the connected Town Council information source when it is available.</div>
    </div>
    <form class="chat-panel__form"><label class="sr-only" for="chat-question">Your question</label>
      <input id="chat-question" name="question" maxlength="2000" placeholder="Type your question" required>
      <button class="primary" type="submit">Send</button>
    </form>`;
  document.body.append(panel);

  const messages = panel.querySelector(".chat-panel__messages");
  const form = panel.querySelector("form");
  const input = panel.querySelector("input");
  let busy = false;

  function appendMessage(text, who, error = false) {
    const message = document.createElement("div");
    message.className = `chat-message${who ? " chat-message--resident" : ""}`;
    if (error) message.setAttribute("data-kind", "error");
    message.textContent = text;
    messages.append(message);
    messages.scrollTop = messages.scrollHeight;
  }

  document.querySelectorAll("[data-open-kaki]").forEach(button => button.addEventListener("click", () => {
    panel.dataset.open = "true";
    input.focus();
  }));
  panel.querySelector("[data-chat-close]").addEventListener("click", () => {
    panel.dataset.open = "false";
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question || busy) return;
    appendMessage(question, true);
    input.value = "";
    busy = true;
    form.querySelector("button").disabled = true;
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, session_id: sessionStorage.getItem("demoName") || "resident" })
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || `Chat returned HTTP ${response.status}.`);
      appendMessage(result.answer, false);
    } catch (error) {
      appendMessage(`Kaki is unavailable right now. ${error.message}`, false, true);
    } finally {
      busy = false;
      form.querySelector("button").disabled = false;
      input.focus();
    }
  });
})();
