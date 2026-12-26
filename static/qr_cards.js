// Manager QR page (SPEC R10, A34): draw one QR code per card from its data-url.
// The server builds every link; this script only draws them and never builds
// HTML from strings. The library is a local copy (static/vendor/qrcode.min.js).
(function () {
  "use strict";
  var printButton = document.getElementById("print");
  if (printButton) printButton.addEventListener("click", function () { window.print(); });

  if (typeof QRCode !== "function") {
    document.getElementById("qr-error").hidden = false;
    return;
  }
  var boxes = document.querySelectorAll(".qr[data-url]");
  for (var i = 0; i < boxes.length; i++) {
    var box = boxes[i];
    // Render large, then scale down with CSS, so the print stays sharp.
    new QRCode(box, {
      text: box.getAttribute("data-url"),
      width: 512,
      height: 512,
      colorDark: "#000000",
      colorLight: "#ffffff",
      correctLevel: QRCode.CorrectLevel.M
    });
    box.removeAttribute("title");  // qrcodejs sets title=url; the URL is printed below anyway
  }
})();
