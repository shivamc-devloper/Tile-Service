(function () {
  const estimateBtn = document.getElementById("estimateBtn");
  const cacheBtn = document.getElementById("cacheBtn");
  const refreshRegionsBtn = document.getElementById("refreshRegionsBtn");
  const searchBtn = document.getElementById("searchBtn");
  const searchOutput = document.getElementById("searchOutput");
  const estimateOutput = document.getElementById("estimateOutput");
  const jobOutput = document.getElementById("jobOutput");
  const regionsTableBody = document.getElementById("regionsTableBody");
  const regionInput = document.getElementById("regionQuery");
  const locationSuggestions = document.getElementById("locationSuggestions");

  let lastEstimateRequest = null;
  let lastJobId = null;
  let jobPollHandle = null;
  let map = null;
  let mapLoaded = false;
  let pendingBBox = null;
  let geocodeTimeout = null;
  let geocodeResults = [];

  function initMap() {
    if (!document.getElementById("map") || !window.maplibregl) return;
    map = new maplibregl.Map({
      container: "map",
      style: "/static/style.json",
      center: [0, 0],
      zoom: 1,
    });
    try {
      map.addControl(new maplibregl.NavigationControl(), "top-right");
    } catch (e) {}
    map.on("load", () => {
      mapLoaded = true;
      if (pendingBBox) {
        const b = pendingBBox;
        pendingBBox = null;
        showBBox(b);
      }
    });
  }

  function showBBox(bbox) {
    if (!bbox) return;
    const bounds = [
      [bbox.min_lon, bbox.min_lat],
      [bbox.max_lon, bbox.max_lat],
    ];
    const poly = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: {},
          geometry: {
            type: "Polygon",
            coordinates: [[
              [bbox.min_lon, bbox.min_lat],
              [bbox.max_lon, bbox.min_lat],
              [bbox.max_lon, bbox.max_lat],
              [bbox.min_lon, bbox.max_lat],
              [bbox.min_lon, bbox.min_lat],
            ]],
          },
        },
      ],
    };
    if (!map || !mapLoaded) {
      pendingBBox = bbox;
      return;
    }
    if (!map.getSource("region")) {
      map.addSource("region", { type: "geojson", data: poly });
      map.addLayer({
        id: "region-fill",
        type: "fill",
        source: "region",
        paint: { "fill-color": "#0f766e", "fill-opacity": 0.15 },
      });
      map.addLayer({
        id: "region-line",
        type: "line",
        source: "region",
        paint: { "line-color": "#0f766e", "line-width": 2 },
      });
    } else {
      map.getSource("region").setData(poly);
    }
    try { map.fitBounds(bounds, { padding: 20, animate: true }); } catch (e) {}
  }

  function clearLocationSuggestions() {
    if (!locationSuggestions) return;
    locationSuggestions.innerHTML = "";
  }

  function renderLocationSuggestions(results) {
    if (!locationSuggestions) return;
    locationSuggestions.innerHTML = "";
    if (!Array.isArray(results) || results.length === 0) return;
    const list = document.createElement("div");
    list.className = "suggestions-list";
    results.forEach((item, index) => {
      const div = document.createElement("div");
      div.className = "suggestion-item";
      div.textContent = item.name || "(no name)";
      div.addEventListener("click", () => {
        selectGeocodedLocation(index);
      });
      list.appendChild(div);
    });
    locationSuggestions.appendChild(list);
  }

  async function runGeocode(query) {
    if (!query) {
      geocodeResults = [];
      clearLocationSuggestions();
      searchOutput.textContent = "";
      return;
    }
    const body = { query: query, max_results: 5 };
    searchOutput.textContent = "Searching...";
    try {
      const resp = await fetch("/geocode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await resp.json();
      if (!resp.ok) {
        searchOutput.textContent = `Error: ${data.detail || resp.statusText}`;
        clearLocationSuggestions();
        return;
      }
      geocodeResults = Array.isArray(data) ? data : [];
      renderLocationSuggestions(geocodeResults);
      searchOutput.textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      searchOutput.textContent = `Request failed: ${err}`;
      clearLocationSuggestions();
    }
  }

  function onRegionInputChange() {
    if (!regionInput) return;
    const query = regionInput.value.trim();
    if (geocodeTimeout) {
      window.clearTimeout(geocodeTimeout);
    }
    geocodeTimeout = window.setTimeout(() => {
      runGeocode(query);
    }, 400);
  }

  async function searchRegions() {
    if (!regionInput) return;
    const query = regionInput.value.trim();
    await runGeocode(query);
  }

  async function selectGeocodedLocation(index) {
    const item = geocodeResults[index];
    if (!item || !item.bbox) return;
    if (regionInput) {
      regionInput.value = item.name || "";
    }
    const bboxInput = document.getElementById("bboxInput");
    const b = item.bbox;
    if (bboxInput && b) {
      bboxInput.value = `${b.min_lon},${b.min_lat},${b.max_lon},${b.max_lat}`;
    }
    const minZoomEl = document.getElementById("minZoom");
    const maxZoomEl = document.getElementById("maxZoom");
    const minZoom = minZoomEl ? parseInt(minZoomEl.value, 10) : 0;
    const maxZoom = maxZoomEl ? parseInt(maxZoomEl.value, 10) : 0;
    lastEstimateRequest = {
      name: item.name,
      bbox: item.bbox,
      min_zoom: minZoom,
      max_zoom: maxZoom,
    };
    showBBox(item.bbox);
    clearLocationSuggestions();
    try {
      await estimateRegion();
    } catch (e) {}
  }

  function parseBBoxInput(value) {
    if (!value) return null;
    const parts = value.split(",").map((p) => parseFloat(p.trim()));
    if (parts.length !== 4 || parts.some((v) => Number.isNaN(v))) {
      throw new Error("Invalid bbox format. Expected: min_lon,min_lat,max_lon,max_lat");
    }
    return {
      min_lon: parts[0],
      min_lat: parts[1],
      max_lon: parts[2],
      max_lat: parts[3],
    };
  }

  async function estimateRegion() {
    const query = document.getElementById("regionQuery").value.trim();
    const bboxText = document.getElementById("bboxInput").value.trim();
    const minZoom = parseInt(document.getElementById("minZoom").value, 10);
    const maxZoom = parseInt(document.getElementById("maxZoom").value, 10);

    let bbox = null;
    try {
      if (bboxText) bbox = parseBBoxInput(bboxText);
    } catch (err) {
      estimateOutput.textContent = err.message;
      return;
    }

    const body = {
      name: query || null,
      bbox: bbox,
      min_zoom: minZoom,
      max_zoom: maxZoom,
    };
    lastEstimateRequest = body;

    estimateOutput.textContent = "Estimating...";
    try {
      const resp = await fetch("/estimate_region", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await resp.json();
      if (!resp.ok) {
        estimateOutput.textContent = `Error: ${data.detail || resp.statusText}`;
        return;
      }
      estimateOutput.textContent = JSON.stringify(data, null, 2);
      if (data && data.region && data.region.bbox) {
        showBBox(data.region.bbox);
      }
    } catch (err) {
      estimateOutput.textContent = `Request failed: ${err}`;
    }
  }

  async function startCaching() {
    if (!lastEstimateRequest) {
      estimateOutput.textContent = "Run an estimate first before starting caching.";
      return;
    }
    cacheBtn.disabled = true;
    jobOutput.textContent = "Starting caching job...";

    try {
      const body = Object.assign({}, lastEstimateRequest, {
        region_name: lastEstimateRequest.name,
      });
      const resp = await fetch("/cache_region", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await resp.json();
      if (!resp.ok) {
        jobOutput.textContent = `Error: ${data.detail || resp.statusText}`;
        cacheBtn.disabled = false;
        return;
      }
      lastJobId = data.job_id;
      jobOutput.textContent = JSON.stringify(data, null, 2);
      if (jobPollHandle) window.clearInterval(jobPollHandle);
      jobPollHandle = window.setInterval(pollJobStatus, 2000);
    } catch (err) {
      jobOutput.textContent = `Request failed: ${err}`;
      cacheBtn.disabled = false;
    }
  }

  async function pollJobStatus() {
    if (!lastJobId) return;
    try {
      const resp = await fetch(`/cache_status/${encodeURIComponent(lastJobId)}`);
      const data = await resp.json();
      if (!resp.ok) {
        jobOutput.textContent = `Error: ${data.detail || resp.statusText}`;
        return;
      }
      jobOutput.textContent = JSON.stringify(data, null, 2);
      if (data.status === "completed" || data.status === "failed") {
        if (jobPollHandle) {
          window.clearInterval(jobPollHandle);
          jobPollHandle = null;
        }
        cacheBtn.disabled = false;
        refreshRegions();
      }
    } catch (err) {
      jobOutput.textContent = `Status request failed: ${err}`;
    }
  }

  async function refreshRegions() {
    regionsTableBody.innerHTML = "";
    try {
      const resp = await fetch("/cached_regions");
      const data = await resp.json();
      if (!resp.ok) {
        regionsTableBody.innerHTML = `<tr><td colspan="5">Error: ${data.detail || resp.statusText}</td></tr>`;
        return;
      }
      if (!Array.isArray(data) || data.length === 0) {
        regionsTableBody.innerHTML = "<tr><td colspan=\"5\">No regions cached yet.</td></tr>";
        return;
      }
      for (const item of data) {
        const tr = document.createElement("tr");
        const mb = item.disk_usage_bytes / (1024 * 1024);
        tr.innerHTML = `
          <td>${item.name}</td>
          <td>${item.min_zoom} - ${item.max_zoom}</td>
          <td>${item.total_tiles}</td>
          <td>${mb.toFixed(2)}</td>
          <td>${item.created_at}</td>
        `;
        regionsTableBody.appendChild(tr);
      }
    } catch (err) {
      regionsTableBody.innerHTML = `<tr><td colspan="5">Request failed: ${err}</td></tr>`;
    }
  }

  if (estimateBtn) estimateBtn.addEventListener("click", estimateRegion);
  if (cacheBtn) cacheBtn.addEventListener("click", startCaching);
  if (refreshRegionsBtn) refreshRegionsBtn.addEventListener("click", refreshRegions);
  if (searchBtn) searchBtn.addEventListener("click", searchRegions);
  if (regionInput) regionInput.addEventListener("input", onRegionInputChange);

  window.addEventListener("load", () => {
    refreshRegions();
    initMap();
  });
})();
