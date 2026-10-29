// Blog pages only. The GSAP timeline that drives the landing page is not loaded here —
// these pages need the mobile nav panel and a reveal-on-scroll, nothing more.
(function () {
  'use strict';

  // 汉堡面板：行为与 landing.js 中的同名控件保持一致
  var navToggle = document.getElementById('navtoggle');
  var navMenu = document.getElementById('navmenu');
  if (navToggle && navMenu) {
    var setOpen = function (open) {
      navToggle.setAttribute('aria-expanded', String(open));
      navMenu.classList.toggle('open', open);
    };
    navToggle.addEventListener('click', function () {
      setOpen(navToggle.getAttribute('aria-expanded') !== 'true');
    });
    navMenu.addEventListener('click', function (e) {
      if (e.target.tagName === 'A') setOpen(false);
    });
    document.addEventListener('click', function (e) {
      if (!navMenu.contains(e.target) && !navToggle.contains(e.target)) setOpen(false);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && navToggle.getAttribute('aria-expanded') === 'true') {
        setOpen(false);
        navToggle.focus();
      }
    });
  }

  // 导航配色跟着刊头走。body 出厂即 .lit（浅色胶囊，在 sand 正文上读得清），
  // 脚本只负责在深色刊头盖住导航时把 .lit 摘掉。方向是刻意的：
  // 脚本没跑起来 = 一直浅色 = 仍然可读；反过来会在 sand 上留一个看不清的深胶囊。
  var mast = document.querySelector('.bmast');
  if (mast && 'IntersectionObserver' in window) {
    new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        document.body.classList.toggle('lit', !e.isIntersecting);
      });
    }, { rootMargin: '-64px 0px 0px 0px', threshold: 0 }).observe(mast);
  }

  // 进场
  if ('IntersectionObserver' in window) {
    document.body.classList.add('b-reveal');
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add('vis'); io.unobserve(e.target); }
      });
    }, { threshold: 0.16 });
    document.querySelectorAll('.rv').forEach(function (el) { io.observe(el); });
  } else {
    document.querySelectorAll('.rv').forEach(function (el) { el.classList.add('vis'); });
  }
})();
