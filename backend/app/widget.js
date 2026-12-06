/*
 * DocBot — widget de chat intégrable dans n'importe quelle application web.
 *
 * Intégration (une seule ligne) :
 *   <script src="https://VOTRE-SERVEUR/widget.js" data-project="ID_DU_PROJET" defer></script>
 *
 * Options :
 *   data-app-url : URL du front-end DocBot si elle diffère du serveur du script
 *   data-color   : couleur du bouton (ex. "#4f46e5")
 */
(function () {
  var script = document.currentScript;
  if (!script) return;
  var project = script.getAttribute("data-project");
  if (!project) { console.warn("[DocBot] attribut data-project manquant"); return; }
  var appUrl = (script.getAttribute("data-app-url") || new URL(script.src).origin).replace(/\/$/, "");
  var color = script.getAttribute("data-color") || "#4f46e5";

  var button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-label", "Ouvrir l'assistant DocBot");
  button.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';
  button.style.cssText = "position:fixed;bottom:24px;right:24px;width:58px;height:58px;border-radius:50%;border:none;" +
    "background:" + color + ";cursor:pointer;box-shadow:0 8px 24px rgba(0,0,0,.25);z-index:2147483646;display:flex;align-items:center;justify-content:center;";

  var frame = document.createElement("iframe");
  frame.src = appUrl + "/embed/" + encodeURIComponent(project);
  frame.title = "Assistant DocBot";
  frame.style.cssText = "position:fixed;bottom:96px;right:24px;width:380px;max-width:calc(100vw - 32px);height:560px;" +
    "max-height:calc(100vh - 120px);border:none;border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.25);" +
    "z-index:2147483647;display:none;background:white;";

  button.addEventListener("click", function () {
    frame.style.display = frame.style.display === "none" ? "block" : "none";
  });

  document.body.appendChild(frame);
  document.body.appendChild(button);
})();
