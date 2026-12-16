"use strict";
var rtl_flag = !1,
  dark_flag = !1;

function layout_change_default() {
  let t = window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
  layout_change(t);
  var e = document.querySelector('.theme-layout .btn[data-value="default"]');
  e && e.classList.add("active"),
    window
      .matchMedia("(prefers-color-scheme: dark)")
      .addEventListener("change", (e) => {
        layout_change((t = e.matches ? "dark" : "light"));
      });
}

function layout_theme_contrast_change(e) {
  document
    .querySelector("true" === e ? "html" : "body")
    .setAttribute("data-pc-theme_contrast", e);
  var t = document.querySelector(".theme-contrast .btn.active"),
    t =
      (t && t.classList.remove("active"),
      document.querySelector(`.theme-contrast .btn[data-value='${e}']`));
  t && t.classList.add("active");
}

function layout_caption_change(e) {
  "true" == e
    ? document
        .getElementsByTagName("html")[0]
        .setAttribute("data-pc-sidebar-caption", "true")
    : document
        .getElementsByTagName("html")[0]
        .setAttribute("data-pc-sidebar-caption", "false");
  var t = document.querySelector(".theme-nav-caption .btn.active"),
    t =
      (t && t.classList.remove("active"),
      document.querySelector(`.theme-nav-caption .btn[data-value='${e}']`));
  t && t.classList.add("active");
}

function preset_change(e) {
  document.getElementsByTagName("html")[0].setAttribute("class", e),
    document.querySelector(".pct-offcanvas") &&
      (document
        .querySelector(".preset-color > a.active")
        .classList.remove("active"),
      document
        .querySelector(".preset-color > a[data-value='" + e + "']")
        .classList.add("active"));
}

function main_layout_change(e) {
  var t;
  document.getElementsByTagName("html")[0].setAttribute("data-pc-layout", e),
    document.querySelector(".pct-offcanvas") &&
      ((t = document.querySelector(".theme-main-layout > a.active")) &&
        t.classList.remove("active"),
      (t = document.querySelector(
        ".theme-main-layout > a[data-value='" + e + "']"
      ))) &&
      t.classList.add("active");
}

function layout_rtl_change(e) {
  var t,
    a = document.getElementsByTagName("html")[0];
  "true" === e
    ? ((rtl_flag = !0),
      a.setAttribute("data-pc-direction", "rtl"),
      a.setAttribute("dir", "rtl"),
      a.setAttribute("lang", "ar"),
      (t = document.querySelector(".theme-direction .btn.active")) &&
        t.classList.remove("active"),
      (e = document.querySelector(
        ".theme-direction .btn[data-value='true']"
      )) && e.classList.add("active"))
    : ((rtl_flag = !1),
      a.setAttribute("data-pc-direction", "ltr"),
      a.setAttribute("dir", "ltr"),
      a.removeAttribute("lang"),
      (t = document.querySelector(".theme-direction .btn.active")) &&
        t.classList.remove("active"),
      (e = document.querySelector(
        ".theme-direction .btn[data-value='false']"
      )) && e.classList.add("active"));
}

function layout_change(e) {
  // The choice is remembered across pages. Every page calls layout_change('false') while loading; that
  // used to switch back to light each time. Anything other than "dark" or "light" now means "whatever
  // was chosen last", and a real choice is saved.
  if (e === "dark" || e === "light") {
    try { localStorage.setItem("theme", e); } catch (err) {}
  } else {
    try { e = localStorage.getItem("theme") === "dark" ? "dark" : "light"; } catch (err) { e = "light"; }
  }
  // Set theme attribute for CSS
  document.getElementsByTagName("html")[0].setAttribute("data-pc-theme", e);

  // Set CSS variables for green and cream-white theme
  var root = document.documentElement;
  if (e === "dark") {
    root.style.setProperty('--pc-primary', '#1b5e20'); // dark green
    root.style.setProperty('--pc-bg', '#23291e'); // deep greenish background
    root.style.setProperty('--pc-surface', '#2e3b23'); // surface
    root.style.setProperty('--pc-text', '#f5f5e6'); // cream-white text
    root.style.setProperty('--pc-accent', '#aee571'); // light green accent
  } else {
    root.style.setProperty('--pc-primary', '#388e3c'); // green
    root.style.setProperty('--pc-bg', '#f5f5e6'); // cream-white background
    root.style.setProperty('--pc-surface', '#ffffff'); // white surface
    root.style.setProperty('--pc-text', '#1b2a1b'); // dark green text
    root.style.setProperty('--pc-accent', '#aee571'); // light green accent
  }

  // ✅ Fix logo switching using data-light / data-dark attributes
  function updateLogo(selector) {
    var el = document.querySelector(selector);
    if (el) {
      el.src = (e === "dark") ? el.dataset.dark : el.dataset.light;
    }
  }

  updateLogo(".pc-sidebar .m-header .logo-lg");
  updateLogo(".navbar-brand .logo-lg");
  updateLogo(".auth-main.v1 .auth-sidefooter img");
  updateLogo(".footer-top .footer-logo");

  var btn = document.querySelector(".theme-layout .btn.active");
  btn && btn.classList.remove("active");
  btn = document.querySelector(
    `.theme-layout .btn[data-value='${e === "dark" ? "false" : "true"}']`
  );
  btn && btn.classList.add("active");
}

function change_box_container(e) {
  var t = document.querySelector(".pc-content"),
    a = document.querySelector(".footer-wrapper");
  t &&
    a &&
    ("true" === e
      ? (t.classList.add("container"),
        a.classList.add("container"),
        a.classList.remove("container-fluid"))
      : (t.classList.remove("container"),
        a.classList.remove("container"),
        a.classList.add("container-fluid")),
    (t = document.querySelector(".theme-container .btn.active")) &&
      t.classList.remove("active"),
    (a = document.querySelector(`.theme-container .btn[data-value='${e}']`))) &&
    a.classList.add("active");
}

document.addEventListener("DOMContentLoaded", function () {
  "undefined" != typeof Storage && layout_change(localStorage.getItem("theme"));
}),
  document.addEventListener("DOMContentLoaded", function () {
    if (document.querySelectorAll(".preset-color")) {
      for (
        var e = document.querySelectorAll(".preset-color > a"), t = 0;
        t < e.length;
        t++
      )
        e[t].addEventListener("click", function (e) {
          e = e.target;
          preset_change(
            (e = "I" == e.tagName ? e.parentNode : e).getAttribute("data-value")
          );
        });
      for (
        var a = document.querySelectorAll(".theme-layout .btn"), c = 0;
        c < a.length;
        c++
      )
        a[c] &&
          a[c].addEventListener("click", function (e) {
            e.stopPropagation();
            e = e.target;
            var isLight = (e = "SPAN" == e.tagName ? e.parentNode : e).getAttribute("data-value") === "true";
            if (isLight) {
              localStorage.setItem("theme", "light");
              document.documentElement.setAttribute("data-theme", "light");
              layout_change("light");
            } else {
              localStorage.setItem("theme", "dark");
              document.documentElement.setAttribute("data-theme", "dark");
              layout_change("dark");
            }
          });
    }
    document.querySelector(".pct-body") &&
      new SimpleBar(document.querySelector(".pct-body"));
    var o = document.querySelector("#layoutreset");
    o &&
      o.addEventListener("click", function (e) {
        localStorage.clear(),
          location.reload(),
          localStorage.setItem("layout", "vertical");
      });
  });
