import { test } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "vite";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { StaticRouter } from "react-router-dom/server.js";

test("saved conversation starts compact and keeps full AI context behind disclosures", async () => {
  const server = await createServer({
    configFile: false,
    server: { middlewareMode: true, hmr: false, watch: null },
    appType: "custom",
    esbuild: { jsx: "automatic" },
    logLevel: "silent",
  });
  try {
    const { ConversationDetailCard } = await server.ssrLoadModule("/src/components/ConversationDetailCard.tsx");
    const detail = {
      recording: {
        audio_available: true, duration_seconds: 12, recording_ref: "REC-DEMO",
        status: "uploaded", audio_endpoint: "/sample",
        captured_at_client: "2026-08-01T10:00:00Z", received_at_server: "2026-08-01T10:00:00Z",
        mime_type: "audio/webm", size_bytes: 1000,
      },
      consent: {
        consent_ref: "CONSENT-DEMO", consent_method: "verbal",
        consented_at_client: "2026-08-01T10:00:00Z",
      },
      transcript: {
        language_label: "English", is_mock: true, transcript: "DEMO transcript marker",
        translation: "Sample translation", provider_label: "Mock",
      },
      analysis: {
        is_mock: true, stale: false, provider_label: "Mock",
        summary: "DEMO analysis marker",
        insights: [{ id: 1, category_label: "Demand", text: "DEMO insight marker", excerpt: "Sample excerpt" }],
        suggestions: [], follow_up_recommendations: [],
      },
      limitations: ["Sample limitation"],
    };
    const render = props => renderToStaticMarkup(React.createElement(StaticRouter, { location: "/visits/1" },
      React.createElement(ConversationDetailCard, { detail, ...props })));

    const closed = render({});
    const buttons = [...closed.matchAll(/<button[^>]*class="conversation-toggle-button"[^>]*aria-expanded="false"[^>]*aria-controls="([^"]+)"[^>]*><span>([^<]+)<\/span>/g)];
    const expected = ["Recording &amp; consent", "Transcript", "English translation",
      "AI conversation analysis", "AI summary", "AI-extracted insights (1)",
      "BDM-reviewed field suggestions (0)", "Follow-up recommendations (0)", "Evidence &amp; recording limitations"];
    assert.deepEqual(buttons.map(match => match[2]), expected);
    assert.equal(new Set(buttons.map(match => match[1])).size, expected.length);
    for (const [, panelId] of buttons) {
      assert.ok(closed.includes(`id="${panelId}" hidden="" class="conversation-toggle-content"`));
    }
    assert.match(closed, /DEMO insight marker/);
    assert.match(closed, /DEMO transcript marker/);
    assert.match(closed, /DEMO analysis marker/);
    assert.doesNotMatch(closed, /Show details/);
  } finally {
    await server.close();
  }
});
