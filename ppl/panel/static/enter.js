// The page behind the link ppl serve prints. The token goes into the storage of this origin,
// which no other port of 127.0.0.1 can read, and out of the address bar.
try {
  window.localStorage.setItem("ppl-token", new URLSearchParams(window.location.search).get("t"));
  window.location.replace("/" + window.location.hash);
} catch (e) {
  document.body.textContent = "The studio keeps its session in the browser's storage for this " +
    "address, and the browser does not allow it. Allow site data for 127.0.0.1 and open the link again.";
}
