// Gradien ikon sidebar CNG (Custom Icon "cng-*", pack Solid Duotone).
//
// Desk menaruh Custom Icon sebagai <symbol> di dalam #all-symbols yang ber-style display:none.
// Chrome/Firefox tidak merender paint server (linearGradient/radialGradient) yang berada di dalam
// subtree display:none, sehingga fill="url(#...)" pada ikon jadi kosong. Script ini memindahkan
// definisi gradien ke <svg> berukuran nol yang tidak display:none; id-nya tetap sama dan unik
// (prefiks nama ikon), jadi url(#...) di symbol tetap menunjuk ke sana.
(function () {
	const WADAH_ID = "cng-gradien-ikon";
	const SELEKTOR = "#all-symbols linearGradient, #all-symbols radialGradient";

	function wadah() {
		let svg = document.getElementById(WADAH_ID);
		if (!svg) {
			svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
			svg.id = WADAH_ID;
			svg.setAttribute("aria-hidden", "true");
			svg.setAttribute("width", "0");
			svg.setAttribute("height", "0");
			svg.style.cssText = "position:absolute;width:0;height:0;overflow:hidden;pointer-events:none";
			svg.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "defs"));
			document.body.appendChild(svg);
		}
		return svg.firstChild;
	}

	function pindahkan() {
		const gradien = document.querySelectorAll(SELEKTOR);
		if (!gradien.length) return;
		const defs = wadah();
		gradien.forEach((el) => defs.appendChild(el));
	}

	function pasang() {
		pindahkan();
		const sprite = document.getElementById("all-symbols");
		if (sprite && !sprite.dataset.cngGradien) {
			sprite.dataset.cngGradien = "1";
			new MutationObserver(pindahkan).observe(sprite, { childList: true, subtree: true });
		}
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", pasang);
	} else {
		pasang();
	}
	$(document).on("app_ready", pasang);
})();
