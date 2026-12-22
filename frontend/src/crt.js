// The CRT overlay's switches.
//
//   ?crt=off            no overlay and no curvature (screenshots, usability sessions)
//   data-crt-curve      on <html> in index.html: "on" or "off", the default for the
//                       barrel curvature. ?curve=on or ?curve=off overrides it.
//
// The curvature is an SVG displacement filter over the whole page. It bends only the
// picture: the browser still finds clicks where things were before bending.
// @ts-check

const CURVE_PX = 10; // how far the very corners are pulled in, in CSS pixels
const SVG_NS = "http://www.w3.org/2000/svg";

/** A picture whose red and green say how far to shift each point across and down. */
function displacementMap() {
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const image = ctx.createImageData(size, size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = (x / (size - 1)) * 2 - 1;
      const v = (y / (size - 1)) * 2 - 1;
      const i = (y * size + x) * 4;
      image.data[i] = Math.round(127.5 + 127.5 * u * v * v);
      image.data[i + 1] = Math.round(127.5 + 127.5 * v * u * u);
      image.data[i + 2] = 0;
      image.data[i + 3] = 255;
    }
  }
  ctx.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

function addCurveFilter() {
  const make = (name, attrs) => {
    const node = document.createElementNS(SVG_NS, name);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    return node;
  };
  const svg = make("svg", { class: "crt-filter", "aria-hidden": "true" });
  const filter = make("filter", {
    id: "crt-curve", x: 0, y: 0, width: 1, height: 1, "color-interpolation-filters": "sRGB",
  });
  filter.append(
    make("feImage", { href: displacementMap(), preserveAspectRatio: "none", result: "map" }),
    make("feDisplacementMap", {
      in: "SourceGraphic", in2: "map", scale: CURVE_PX * 2, xChannelSelector: "R", yChannelSelector: "G",
    }),
  );
  svg.append(filter);
  document.body.append(svg);
}

export function setupCrt() {
  const root = document.documentElement;
  const query = new URLSearchParams(window.location.search);
  if (query.get("crt") === "off") root.setAttribute("data-crt", "off");
  const curve = query.get("curve");
  if (curve === "on" || curve === "off") root.setAttribute("data-crt-curve", curve);
  if (root.getAttribute("data-crt-curve") === "on" && root.getAttribute("data-crt") !== "off") addCurveFilter();
}
