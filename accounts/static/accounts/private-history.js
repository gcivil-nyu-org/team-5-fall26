"use strict";

// A history snapshot may survive HTTP cache-control rules. Hide the private
// page before the browser saves it, and never reveal it again on restoration.
// The new server response uses the current session (or redirects to login).
window.addEventListener("pagehide", (event) => {
    if (event.persisted) {
        document.documentElement.style.visibility = "hidden";
    }
});

window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
        document.documentElement.style.visibility = "hidden";
        window.location.reload();
    }
});
