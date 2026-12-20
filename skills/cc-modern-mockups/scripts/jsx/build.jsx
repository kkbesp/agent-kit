#include "lib.jsxinc"
#include "surface.jsxinc"
// Сборка по инструкции автора конструктора (слой File info, блок «Настройка»):
//   1) логотипы — в символы-заглушки, 2) цвета — в глобальные образцы папки Project, 3) шрифты — в стили абзаца STYLE - 1/2.
// Всё остальное в макетах подстраивается само. arguments = [config.json]
// Конфиг: { source, work, tmp, colors:{'Color 1':'#rrggbb'}, styles:{'STYLE - 1 - Title':'PostScript-имя'},
//           symbols:{'Logo Sign':{file, frames:[[w,h]], maxDiag, scale}}, texts:[{find,to,board}], steps:[…] }
(function (argv) {
  app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
  var cfg = readJSON(argv[0]), log = [], t0 = new Date().getTime(), doc, k, i;
  // Журнал пишется и в файл <tmp>/progress.log: при зависании Illustrator по нему видно, на какой области он встал.
  function progress(s) { try { var pf = new File(cfg.tmp + '/progress.log'); pf.encoding = 'UTF-8'; pf.lineFeed = 'Unix'; pf.open('a'); pf.writeln(Math.round((new Date().getTime() - t0) / 1000) + 's ' + s); pf.close(); } catch (eP) {} }
  function note(s) { log.push(Math.round((new Date().getTime() - t0) / 1000) + 's ' + s); progress(s); }
  function has(step) { if (!cfg.steps) return true; for (var q = 0; q < cfg.steps.length; q++) if (cfg.steps[q] === step) return true; return false; }

  // Рабочая копия: исходник конструктора не трогаем.
  if (has('open')) {
    // Прежние рабочие копии из того же каталога закрываем без сохранения; чужие открытые документы не трогаем.
    var wdir = decodeURI(new File(cfg.work).parent.fsName);
    for (i = app.documents.length - 1; i >= 0; i--) {
      try { if (decodeURI(app.documents[i].fullName.parent.fsName) === wdir) app.documents[i].close(SaveOptions.DONOTSAVECHANGES); } catch (eD) {}
    }
    doc = app.open(new File(cfg.source));
    var so = new IllustratorSaveOptions(); so.pdfCompatible = false; so.compressed = true;
    var wf = new File(cfg.work); if (!wf.parent.exists) wf.parent.create();
    doc.saveAs(wf, so);
    note('рабочая копия ' + wf.fsName);
  } else {
    doc = app.activeDocument;
    if (decodeURI(doc.fullName.fsName) !== decodeURI(new File(cfg.work).fsName)) throw new Error('открыт не тот документ: ' + doc.fullName.fsName);
  }
  var view = parkView(doc);

  // 2) Цвета: глобальные образцы папки Project.
  if (has('colors') && cfg.colors) {
    var was = [];
    for (k in cfg.colors) if (cfg.colors.hasOwnProperty(k)) {
      var sw = doc.swatches.getByName(k);
      if (sw.color.typename !== 'SpotColor') throw new Error('образец не глобальный: ' + k);
      var oc = sw.color.spot.color; was.push(k + ' ' + (oc.typename === 'RGBColor' ? [Math.round(oc.red), Math.round(oc.green), Math.round(oc.blue)].join(',') : oc.typename));
      sw.color.spot.color = rgb(cfg.colors[k]);
    }
    note('цвета (было: ' + was.join(' · ') + ')');
  }

  // 3) Шрифты: стили абзаца.
  if (has('styles') && cfg.styles) {
    var failed = {}, nFailed = 0;
    for (k in cfg.styles) if (cfg.styles.hasOwnProperty(k)) {
      var ps = doc.paragraphStyles.getByName(k), want = app.textFonts.getByName(cfg.styles[k]), got = '';
      // Присваивание иногда бросает Error 9503, хотя шрифт стиля уже сменился, — поэтому верим результату, а не исключению.
      try { ps.characterAttributes.textFont = want; } catch (eS) {}
      try { got = ps.characterAttributes.textFont.name; } catch (eG) {}
      if (got !== want.name) { failed[k] = want; nFailed++; }
    }
    note('стили абзаца' + (nFailed ? ', не применились к стилю: ' + nFailed : ''));
    // Запасной путь и переопределения: каждому абзацу — шрифт его стиля.
    var tfs = doc.textFrames, changed = 0, q2, pp, sn, fn;
    for (i = 0; i < tfs.length; i++) {
      try {
        pp = tfs[i].paragraphs;
        for (q2 = 0; q2 < pp.length; q2++) {
          try { sn = pp[q2].paragraphStyles[0].name; } catch (eP) { continue; }
          if (!cfg.styles.hasOwnProperty(sn)) continue;
          fn = cfg.styles[sn];
          if (pp[q2].characterAttributes.textFont.name !== fn) { pp[q2].characterAttributes.textFont = app.textFonts.getByName(fn); changed++; }
        }
      } catch (eT) {}
    }
    note('абзацев со шрифтом вручную: ' + changed);
  }

  // 1) Логотипы и иконки: символы-заглушки.
  if (has('symbols') && cfg.symbols) {
    var L = buildLayer(doc);
    for (k in cfg.symbols) if (cfg.symbols.hasOwnProperty(k)) {
      var s = cfg.symbols[k], sym = doc.symbols.getByName(k);
      var probe = L.symbolItems.add(sym); probe.position = [view.park[0] - 200, view.park[1] + 200];
      var pb = probe.geometricBounds, cx = (pb[0] + pb[2]) / 2, cy = (pb[1] + pb[3]) / 2;
      var frames = s.frames || [[probe.width, probe.height]];
      probe.remove();
      var art = L.groupItems.createFromFile(new File(s.file));
      if (s.fill) recolor(doc, art, s.fill); // имя глобального образца — логотип будет перекрашиваться вместе с палитрой
      var sc = s.circle ? fitCircle(art, s.circle * (s.scale || 1), cx, cy) : fitArt(art, frames, cx, cy, s.maxDiag, s.scale);
      redefineSymbol(doc, k, art, cfg.tmp);
      note('символ ' + k + ' ← ' + new File(s.file).name + ' ×' + Math.round(sc * 1000) / 1000);
    }
    // Свои символы рядом с заглушками: версии знака, которые ставятся на отдельные носители операцией swap.
    // Тяжёлую гравюру в общие заглушки не кладём: эффекты конструктора пересчитают её по всем экземплярам сразу.
    if (cfg.extraSymbols) for (k in cfg.extraSymbols) if (cfg.extraSymbols.hasOwnProperty(k)) {
      var x = cfg.extraSymbols[k], xa = L.groupItems.createFromFile(new File(x.file));
      if (x.fill) recolor(doc, xa, x.fill);
      fitArt(xa, [[x.size || 300, x.size || 300]], view.park[0], view.park[1]);
      try { doc.symbols.getByName(k).remove(); } catch (eX) {}
      var ns = doc.symbols.add(xa, SymbolRegistrationPoint.SYMBOLCENTERPOINT); ns.name = k;
      xa.remove();
      note('свой символ ' + k);
    }
    dropBuildLayer(doc);
  }

  // Перекраска уже подставленных символов без смены графики: cfg.recolor = { 'Logo Sign': 'Color 1' | '#rrggbb' }.
  // Имя глобального образца привязывает знак к палитре: цветовой вариант после этого — только шаг colors.
  if (has('recolor') && cfg.recolor) {
    for (k in cfg.recolor) if (cfg.recolor.hasOwnProperty(k)) {
      var t2 = new Date().getTime(), src = symbolContents(doc, k), bl = buildLayer(doc), ra;
      ra = src.layer ? groupLayerItems(src.layer, bl) : bl.pageItems[0];
      recolor(doc, ra, cfg.recolor[k]);
      redefineSymbol(doc, k, ra, cfg.tmp);
      note('символ ' + k + ' → ' + cfg.recolor[k] + ' ' + Math.round((new Date().getTime() - t2) / 1000) + 's');
    }
    dropBuildLayer(doc);
  }

  // Содержимое мокапов: версия знака, размер, место, тексты и вёрстка каждой поверхности (см. surface.jsxinc).
  if (has('surfaces') && cfg.surfaces && cfg.surfaces.length) {
    var abs2 = artboardList(doc), topsMap = boardTops(doc, abs2), plan = [], sf, ab2, tg, done = 0, bad = [];
    for (i = 0; i < cfg.surfaces.length; i++) {
      sf = cfg.surfaces[i];
      if (cfg.only && (',' + cfg.only.join(',') + ',').indexOf(',' + sf.board + ',') < 0) continue;
      ab2 = findArtboard(abs2, sf.board);
      try {
        if (!ab2) throw new Error('нет области');
        tg = sf.at === undefined ? null : itemByPath(topsMap[ab2.n], sf.at);
        plan.push({ sf: sf, ab: ab2, target: tg, tops: topsMap[ab2.n] });
      } catch (eR) { bad.push(sf.board + ' ' + sf.at + ': ' + eR.message); }
    }
    for (i = 0; i < plan.length; i++) {
      var pl = plan[i], t1 = new Date().getTime(), surf = null;
      progress(pl.sf.board + ' ' + pl.sf.at);
      try {
        surf = openSurface(doc, pl.ab, pl.target, pl.tops);
        done += applyOps(surf, pl.sf.ops);
      } catch (eO) { bad.push(pl.sf.board + ' ' + pl.sf.at + ': ' + eO.message + (eO.line ? ' @' + eO.line : '')); }
      try { if (surf) closeSurface(surf); } catch (eC) { bad.push(pl.sf.board + ' ' + pl.sf.at + ' сборка огибающей: ' + eC.message); }
      var dt = (new Date().getTime() - t1) / 1000;
      if (dt > 5) note('долго: ' + pl.sf.board + ' ' + pl.sf.at + ' ' + Math.round(dt) + 's');
    }
    note('поверхностей ' + plan.length + ', операций ' + done + (bad.length ? '\n  ОШИБКИ:\n  ' + bad.join('\n  ') : ''));
  }

  // Основная версия знака на всех носителях: cfg.engrave = { map: {'Logo Sign': 'E Sign', …}, boards: [...] }.
  // Проход по области целиком (группы и огибающие): каждый оставшийся экземпляр заглушки меняется на свой символ
  // с основной версией, размер и место сохраняются. Повторный запуск безвреден — менять уже нечего.
  if (has('engrave') && cfg.engrave) {
    var abs3 = artboardList(doc), tops3 = boardTops(doc, abs3), eTotal = 0, eBad = [], eb, en, et, eq;
    for (eq = 0; eq < cfg.engrave.boards.length; eq++) {
      var en0 = cfg.engrave.boards[eq];
      if (cfg.only && (',' + cfg.only.join(',') + ',').indexOf(',' + en0 + ',') < 0) continue;
      eb = findArtboard(abs3, en0); et = new Date().getTime();
      progress('основная версия: ' + en0);
      try {
        if (!eb) throw new Error('нет области');
        en = deepSwap(openSurface(doc, eb, null, tops3[eb.n]), cfg.engrave.map); eTotal += en;
      } catch (eE) { eBad.push(en0 + ': ' + eE.message + (eE.line ? ' @' + eE.line : '')); }
      et = (new Date().getTime() - et) / 1000;
      if (et > 5) note('долго: основная версия на ' + en0 + ' ' + Math.round(et) + 's');
    }
    note('основная версия знака: заменено экземпляров ' + eTotal + (eBad.length ? '\n  ОШИБКИ:\n  ' + eBad.join('\n  ') : ''));
  }

  // Тексты-заглушки, до которых дотягивается DOM (вне огибающих и символов).
  if (has('texts') && cfg.texts && cfg.texts.length) {
    var abs = artboardList(doc), frames2 = doc.textFrames, n = 0, miss = [];
    var used = []; for (i = 0; i < cfg.texts.length; i++) used.push(0);
    for (i = 0; i < frames2.length; i++) {
      var tf = frames2[i], body = norm(tf.contents), ab = null, j, r;
      for (j = 0; j < cfg.texts.length; j++) {
        r = cfg.texts[j];
        if (norm(r.find) !== body) continue;
        if (r.board) { if (ab === null) { ab = artboardAt(abs, tf.geometricBounds); ab = ab ? ab.name : ''; } if (r.board !== ab) continue; }
        try { tf.contents = String(r.to).replace(/\n/g, '\r'); n++; used[j]++; } catch (e) { miss.push(r.find + ': ' + e); }
        break;
      }
    }
    for (j = 0; j < cfg.texts.length; j++) if (!used[j]) miss.push('нет: ' + cfg.texts[j].find.substr(0, 40) + (cfg.texts[j].board ? ' @' + cfg.texts[j].board : ''));
    note('тексты ' + n + (miss.length ? ' | ' + miss.join(' ; ') : ''));
  }

  restoreView(doc, view);
  if (has('save')) { doc.save(); note('сохранено'); }
  return log.join('\n');
})(arguments);
