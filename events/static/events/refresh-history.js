"use strict";

// A back/forward cache restore reuses the old DOM, including registration
// buttons. Reload the current URL to get the latest server-rendered state.
window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
        window.location.reload();
    }
});
