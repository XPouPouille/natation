// Client API minimal pour le backend Natation (même origine).
const Api = (() => {
  async function request(method, path, body) {
    const opts = { method, headers: {} };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(path, opts);
    if (!resp.ok) {
      let detail = resp.statusText;
      try {
        const data = await resp.json();
        detail = data.detail || JSON.stringify(data);
      } catch (e) { /* ignore */ }
      throw new Error(detail || `Erreur HTTP ${resp.status}`);
    }
    if (resp.status === 204) return null;
    return resp.json();
  }

  return {
    get: (path) => request("GET", path),
    post: (path, body) => request("POST", path, body ?? {}),
    put: (path, body) => request("PUT", path, body ?? {}),

    // Club
    getClub: () => request("GET", "/api/club"),
    setClub: (payload) => request("POST", "/api/club", payload),
    searchFfnClubs: (q) => request("GET", `/api/club/ffn-search?q=${encodeURIComponent(q || "")}`),

    // Nageurs
    listSwimmers: (params = {}) => {
      const qs = new URLSearchParams(params).toString();
      return request("GET", `/api/swimmers${qs ? "?" + qs : ""}`);
    },
    getSwimmerResults: (id, params = {}) => {
      const qs = new URLSearchParams(params).toString();
      return request("GET", `/api/swimmers/${id}/results${qs ? "?" + qs : ""}`);
    },

    // Meta
    listDisciplines: () => request("GET", "/api/meta/disciplines"),
    listDistances: () => request("GET", "/api/meta/distances"),
    listCategories: () => request("GET", "/api/meta/categories"),
    listImportedYears: () => request("GET", "/api/meta/imported-years"),

    // Live FFN (liveffn.com)
    listLiveCompetitions: (recentlyFinished = false) =>
      request("GET", `/api/live/competitions?recently_finished=${recentlyFinished ? "true" : "false"}`),
    getLiveEvents: (competitionId) => request("GET", `/api/live/${competitionId}/events`),
    getLiveEventResults: (competitionId, epreuveId) =>
      request("GET", `/api/live/${competitionId}/events/${epreuveId}/results`),
    getLiveClubResults: (competitionId) => request("GET", `/api/live/${competitionId}/club-results`),

    // Settings
    getSettings: () => request("GET", "/api/settings"),
    updateSettings: (payload) => request("PUT", "/api/settings", payload),
    getCategoryRules: () => request("GET", "/api/settings/categories"),
    saveCategoryRules: (rules) => request("PUT", "/api/settings/categories", rules),

    // Import
    triggerImport: (years) => request("POST", "/api/import/run", { years: years || null }),
    triggerTargetedImport: (year) => request("POST", "/api/import/targeted", { year }),
    triggerSwimmerImport: (iuf) => request("POST", "/api/import/swimmer", { iuf }),
    importStatus: () => request("GET", "/api/import/status"),
    importRuns: (limit = 20) => request("GET", `/api/import/runs?limit=${limit}`),

    // Sauvegarde / restauration
    backupInfo: () => request("GET", "/api/backup/info"),
    backupExportUrl: () => "/api/backup/export",
    backupImport: async (file) => {
      const formData = new FormData();
      formData.append("file", file);
      const resp = await fetch("/api/backup/import", { method: "POST", body: formData });
      if (!resp.ok) {
        let detail = resp.statusText;
        try {
          const data = await resp.json();
          detail = data.detail || JSON.stringify(data);
        } catch (e) { /* ignore */ }
        throw new Error(detail || `Erreur HTTP ${resp.status}`);
      }
      return resp.json();
    },
  };
})();
