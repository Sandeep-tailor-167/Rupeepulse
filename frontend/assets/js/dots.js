/* Interactive dot-matrix background (shared). Include once per page with a
   <canvas id="dotMatrixBg"> element present. */
(function () {
  var c = document.getElementById("dotMatrixBg");
  if (!c) return;
  var ctx = c.getContext("2d");
  var mouse = { x: -9999, y: -9999 };
  var spacing = 24;
  function resize() { c.width = window.innerWidth; c.height = window.innerHeight; }
  window.addEventListener("resize", resize);
  window.addEventListener("mousemove", function (e) { mouse.x = e.clientX; mouse.y = e.clientY; });
  window.addEventListener("mouseleave", function () { mouse.x = -9999; mouse.y = -9999; });
  resize();
  (function draw() {
    ctx.clearRect(0, 0, c.width, c.height);
    for (var x = 12; x < c.width; x += spacing) {
      for (var y = 12; y < c.height; y += spacing) {
        var dx = x - mouse.x, dy = y - mouse.y;
        var dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < 140) {
          var intensity = 1 - dist / 140;
          ctx.beginPath();
          ctx.arc(x, y, 1.4 + intensity * 2.2, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(200,138,75," + (0.24 + intensity * 0.62) + ")";
          ctx.fill();
        }
      }
    }
    requestAnimationFrame(draw);
  })();
})();
