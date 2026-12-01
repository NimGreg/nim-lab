/**
 * Rendu markdown minimal, sans dépendance.
 *
 * Tout le texte est échappé AVANT la mise en forme : le HTML produit par un
 * modèle ne peut donc pas s'exécuter. Seuls les liens http(s) sont cliquables.
 */
(function (global) {
  "use strict";

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function inline(text) {
    let out = text;
    // code en ligne d'abord : son contenu ne subit aucune autre transformation
    const codes = [];
    out = out.replace(/`([^`\n]+)`/g, function (_match, body) {
      codes.push(body);
      return "\u0000" + (codes.length - 1) + "\u0000";
    });
    out = out.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    out = out.replace(/(^|[\s(])_([^_\n]+)_/g, "$1<em>$2</em>");
    out = out.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
    out = out.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, function (_m, label, href) {
      return '<a href="' + href + '" rel="noreferrer noopener" target="_blank">' + label + "</a>";
    });
    out = out.replace(/\u0000(\d+)\u0000/g, function (_m, index) {
      return "<code>" + codes[Number(index)] + "</code>";
    });
    return out;
  }

  function flushList(state, chunks) {
    if (state.list) {
      chunks.push("</" + state.list + ">");
      state.list = null;
    }
  }

  function flushParagraph(state, chunks) {
    if (state.paragraph.length) {
      chunks.push("<p>" + inline(state.paragraph.join("<br>")) + "</p>");
      state.paragraph = [];
    }
  }

  /**
   * Convertit du markdown (déjà considéré comme non sûr) en HTML échappé.
   * @param {string} source
   * @returns {string}
   */
  function render(source) {
    const lines = escapeHtml(source == null ? "" : source).split(/\r?\n/);
    const chunks = [];
    const state = { list: null, paragraph: [] };
    let inCode = false;
    let codeLines = [];
    let codeLang = "";

    for (const line of lines) {
      const fence = line.match(/^\s*```+\s*([\w+-]*)\s*$/);
      if (fence) {
        if (inCode) {
          chunks.push(
            '<pre data-lang="' + codeLang + '"><code>' + codeLines.join("\n") + "</code></pre>"
          );
          inCode = false;
          codeLines = [];
          codeLang = "";
        } else {
          flushParagraph(state, chunks);
          flushList(state, chunks);
          inCode = true;
          codeLang = fence[1] || "";
        }
        continue;
      }
      if (inCode) {
        codeLines.push(line);
        continue;
      }

      if (!line.trim()) {
        flushParagraph(state, chunks);
        flushList(state, chunks);
        continue;
      }

      const heading = line.match(/^(#{1,6})\s+(.*)$/);
      if (heading) {
        flushParagraph(state, chunks);
        flushList(state, chunks);
        const level = Math.min(6, heading[1].length) + 1; // h1 réservé à la page
        chunks.push("<h" + level + ">" + inline(heading[2]) + "</h" + level + ">");
        continue;
      }

      if (/^\s*(\*\s*){3,}$|^\s*(-\s*){3,}$|^\s*(_\s*){3,}$/.test(line)) {
        flushParagraph(state, chunks);
        flushList(state, chunks);
        chunks.push("<hr>");
        continue;
      }

      const quote = line.match(/^\s*&gt;\s?(.*)$/);
      if (quote) {
        flushParagraph(state, chunks);
        flushList(state, chunks);
        chunks.push("<blockquote>" + inline(quote[1]) + "</blockquote>");
        continue;
      }

      const bullet = line.match(/^\s*[-*+]\s+(.*)$/);
      const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
      if (bullet || numbered) {
        flushParagraph(state, chunks);
        const kind = bullet ? "ul" : "ol";
        if (state.list !== kind) {
          flushList(state, chunks);
          chunks.push("<" + kind + ">");
          state.list = kind;
        }
        chunks.push("<li>" + inline((bullet || numbered)[1]) + "</li>");
        continue;
      }

      flushList(state, chunks);
      state.paragraph.push(line.trim());
    }

    if (inCode) {
      chunks.push('<pre data-lang="' + codeLang + '"><code>' + codeLines.join("\n") + "</code></pre>");
    }
    flushParagraph(state, chunks);
    flushList(state, chunks);
    return chunks.join("\n");
  }

  global.NimMarkdown = { render: render, escapeHtml: escapeHtml };
})(window);
