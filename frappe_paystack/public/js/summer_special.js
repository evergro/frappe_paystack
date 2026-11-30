(function () {
  const C = {
    wa: "27829254447", disc: 0.25, r1: 1, min: 315, max: 495,
    prices: {
      Basic: [200, 400, 600], Standard: [300, 500, 700], Complete: [400, 600, 800],
    },
    plans: {
      Basic: "Weekly mowing, edging, trimming and tidy-up",
      Standard: "<b>Everything in Basic, plus:</b> pavement weed control",
      Complete: "<b>Everything in Standard, plus:</b> bed turning and shrub trimming",
    },
    tag: {
      Basic: "For a neat, mown lawn", Standard: "For a lawn with clean paving", Complete: "For a garden that’s always show-ready",
    },
    std: ["sky city", "milano", "leopards rest", "leopard's rest"], cust: ["nigel", "heidelberg", "alberton"],
  };

  const L = {
    long: { vb: [236, 368], z1: [[75, 1, 160, 58]], z2: [[1, 62, 234, 79]], h: [58, 141, 135, 86], z3: [[1, 228, 234, 139]] },
    wide: { vb: [368, 236], z1: [[120, 1, 247, 36]], z2: [[1, 40, 366, 52]], h: [90, 92, 188, 60], z3: [[1, 153, 366, 82]] },
    compact: { vb: [236, 236], z1: [[75, 1, 160, 36]], z2: [[1, 40, 234, 52]], h: [58, 92, 120, 50], z3: [[1, 145, 234, 90]] },
    side: { vb: [300, 260], z1: [[100, 1, 199, 36]], z2: [[1, 40, 298, 70]], h: [1, 110, 110, 100], z3: [[112, 110, 187, 149], [1, 211, 110, 48]] },
  };
  const NAMES = { long: "Long yard", wide: "Wide yard", compact: "House fills the yard", side: "House to one side" };
  const ZN = { 1: "Outside the gate", 2: "Front yard", 3: "Back yard" };

  // State
  const S = {
    addr: "", lat: null, lng: null, kind: "", area: null, layout: "long",
    zones: { 1: 0, 2: 0, 3: 0 }, plan: "Standard", tracing: false,
    details: { name: "", email: "", phone: "" }
  };

  const $ = (id) => document.getElementById(id);
  function show(id) {
    document.querySelectorAll(".step").forEach((s) => s.classList.toggle("on", s.id === id));
    window.scrollTo(0, 0);
  }

  function post(fn, data) {
    return fetch("/api/method/frappe_paystack.api." + fn, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": window.SS.csrf },
      body: JSON.stringify({ ...data, promo: "SUMMER26", src: window.SS.src }),
    }).then(r => r.json()).then(j => j.message || { ok: false });
  }

  // --- Map and Init ---
  window.initSS = function () {
    const geo = new google.maps.Geocoder();
    const map = new google.maps.Map($("map"), {
      center: { lat: -26.27, lng: 28.12 }, zoom: 12, mapTypeId: "hybrid",
      streetViewControl: false, fullscreenControl: false,
    });
    const marker = new google.maps.Marker({ map: map, draggable: true });

    if ($("find")) $("find").onclick = () => {
      const q = $("addr").value.trim();
      if (q.length < 4) return;
      geo.geocode({ address: q + ", Gauteng, South Africa" }, (r) => {
        if (!r[0]) { alert("Not found"); return; }
        S.addr = r[0].formatted_address;
        const k = C.std.some(a => S.addr.toLowerCase().includes(a)) ? "std" : (C.cust.some(a => S.addr.toLowerCase().includes(a)) ? "custom" : "out");
        if (k === "out") { show("outside"); $("outAddr").textContent = S.addr; return; }
        show("pin"); $("addrShow").textContent = S.addr;
        map.setCenter(r[0].geometry.location); map.setZoom(19); marker.setPosition(r[0].geometry.location);
      });
    };
  };

  if ($("goPin")) $("goPin").onclick = () => {
    S.details = { name: $("name").value, email: $("email").value, phone: $("phone").value };
    $("layoutGrid").innerHTML = Object.keys(L).map(k => `
      <button class="bg-white border rounded-2xl p-4 text-left hover:border-accent" data-k="${k}">
        <div class="font-bold text-primary">${NAMES[k]}</div>
      </button>`).join("");
    show("layout");
  };

  if ($("layoutGrid")) $("layoutGrid").onclick = (e) => {
    const b = e.target.closest("button");
    if (b) { S.layout = b.dataset.k; renderPrice(); show("price"); }
  };

  function renderPrice() {
    $("bundleGridPrice").innerHTML = Object.keys(C.prices).map(p => `
      <div class="border rounded-2xl p-4 cursor-pointer hover:border-accent" data-plan="${p}">
        <div class="font-bold text-primary">${p}</div>
        <div>${C.tag[p]}</div>
      </div>`).join("");
    $("priceSummary").textContent = "Select a package above.";
  }

  // Load Maps
  if (window.SS && window.SS.maps) {
    const s = document.createElement("script");
    s.src = "https://maps.googleapis.com/maps/api/js?key=" + window.SS.maps + "&libraries=geometry,places&callback=initSS";
    document.head.appendChild(s);
  }
})();
