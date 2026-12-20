#include "lib.jsxinc"
#include "surface.jsxinc"
// Замер вёрстки: arguments = [«St-1,St-2,…» (имена или «имя#индекс»), out.tsv]
// Для каждой области — строки объектов, по которым проверяются оси и поля:
//   область, путь, вид (text|sym|image|panel), левый край, верх, правый край, низ (pt от левого верхнего угла области,
//   с точностью 0,1), выключка текста (l|c|r), подпись (текст, имя символа или заливка).
// panel — контуры и группы-маски крупнее 30 pt: носители и плашки, внутри которых стоят тексты и знаки.
// Огибающая раскрывается и собирается обратно: путь её содержимого — «…/i», координаты — в плоскости развёртки.
// Документ не сохраняется.
(function (argv) {
  app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
  var doc = app.activeDocument, abs = artboardList(doc), topsMap = boardTops(doc, abs), names = String(argv[0]).split(','), out = [], q, envN = 0;
  function r1(v) { return Math.round(v * 10) / 10; }
  function row(ab, path, kind, b, just, label) {
    out.push([ab.name, path, kind, r1(b[0] - ab.r[0]), r1(ab.r[1] - b[1]), r1(b[2] - ab.r[0]), r1(ab.r[1] - b[3]), just, String(label).replace(/[\t\n\r]/g, ' ').substr(0, 80)].join('\t'));
  }
  function just(tf) {
    try { var j = tf.paragraphs[0].paragraphAttributes.justification; return j === Justification.CENTER ? 'c' : (j === Justification.RIGHT ? 'r' : 'l'); } catch (e) { return 'l'; }
  }
  function walk(ab, list, path, sep) {
    var i, it, p, t, b, k, kids, s;
    for (i = 0; i < list.length; i++) {
      it = list[i]; p = path + (path ? sep : '') + i;
      try { if (it.hidden) continue; } catch (eH) { continue; }
      t = it.typename; b = it.geometricBounds;
      if (t === 'TextFrame') row(ab, p, 'text', boundsOf(it), just(it), norm(it.contents));
      else if (t === 'SymbolItem') row(ab, p, 'sym', b, '', it.symbol.name);
      else if (t === 'PlacedItem' || t === 'RasterItem') row(ab, p, 'image', b, '', it.name || t);
      else if (t === 'PathItem' || t === 'CompoundPathItem') {
        if (b[2] - b[0] >= 30 && b[1] - b[3] >= 30) {
          var lab = 'path'; try { lab = t === 'PathItem' ? (it.clipping ? 'clip' : (it.filled ? swatchLabel(it.fillColor) : 'nofill')) : swatchLabel(it.pathItems[0].fillColor); } catch (eL) {}
          row(ab, p, 'panel', b, '', lab);
        }
      } else if (t === 'GroupItem') {
        kids = []; for (k = 0; k < it.pageItems.length; k++) kids.push(it.pageItems[k]);
        walk(ab, kids, p, '.');
      } else if (t === 'PluginItem') {
        s = null;
        try { s = openSurface(doc, ab, it, null); envN++; walk(ab, s.items, p + '/', ''); } catch (eE) {}
        try { if (s) closeSurface(s); } catch (eC) {}
      }
    }
  }
  for (q = 0; q < names.length; q++) {
    var ab = findArtboard(abs, names[q]);
    if (!ab) { out.push(names[q] + '\t\tnone'); continue; }
    walk(ab, topsMap[ab.n] || [], '', '.');
  }
  writeText(argv[1], out.join('\n') + '\n');
  return 'областей ' + names.length + ', строк ' + out.length + ', огибающих ' + envN;
})(arguments);
