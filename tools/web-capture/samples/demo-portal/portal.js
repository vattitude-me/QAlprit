// Shared by the signed-in pages: send visitors without a session to the sign-in page.
(function () {
  if (!/(^|; )session=ok/.test(document.cookie)) {
    location.replace("login.html?next=" + encodeURIComponent(location.pathname + location.search));
  }
})();
function esc(s) {
  return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; });
}
function header(current) {
  return '<header><strong>Demo People Portal</strong><nav aria-label="Main">' +
    '<a href="people.html"' + (current === "people" ? ' aria-current="page"' : "") + '>People</a>' +
    '<a href="login.html" onclick="document.cookie=\'session=; path=/; max-age=0\'">Sign out</a></nav></header>';
}
