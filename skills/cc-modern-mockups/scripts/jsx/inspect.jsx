#include "lib.jsxinc"
#include "surface.jsxinc"
// Дерево объектов одной монтажной области: arguments = [«имя» или «имя#индекс», out.txt, глубина (по умолчанию 7)]
// Строка: путь, тип, имя, ширина×высота, левый верхний угол относительно области, заливка / символ / текст.
// Путь «0.1.0» — адрес поверхности для surfaces[].at. Огибающая (PluginItem) раскрывается: её содержимое печатается
// строками «…/i» — i это селектор {i: …} внутри этой поверхности. Документ не сохраняется и не меняется.
(function (argv) {
  app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
  var doc = app.activeDocument, abs = artboardList(doc), ab = findArtboard(abs, argv[0]);
  if (!ab) throw new Error('нет области ' + argv[0]);
  var maxD = argv.length > 2 ? Number(argv[2]) : 7, out = [], tops = boardTops(doc, abs)[ab.n] || [], envs = [];
  function line(it, d, path) {
    var b = it.geometricBounds, s = '', t = it.typename, i;
    for (i = 0; i < d; i++) s += '  ';
    s += path + ' ' + t + (it.name ? ' «' + it.name + '»' : '') + ' ' + Math.round(b[2] - b[0]) + '×' + Math.round(b[1] - b[3]) + ' @' + Math.round(b[0] - ab.r[0]) + ',' + Math.round(ab.r[1] - b[1]);
    try {
      if (t === 'PathItem') s += it.clipping ? ' clip' : (it.filled ? ' fill=' + swatchLabel(it.fillColor) : '') + (it.stroked ? ' stroke=' + swatchLabel(it.strokeColor) : '');
      else if (t === 'CompoundPathItem') s += ' fill=' + swatchLabel(it.pathItems[0].fillColor) + ' paths=' + it.pathItems.length;
      else if (t === 'SymbolItem') s += ' sym=' + it.symbol.name;
      else if (t === 'TextFrame') s += ' ' + it.textRange.characterAttributes.textFont.name + ' ' + Math.round(it.textRange.characterAttributes.size * 10) / 10 + ' ' + swatchLabel(it.textRange.characterAttributes.fillColor) + ' «' + norm(it.contents).replace(/\n/g, '⏎').substr(0, 70) + '»';
      else if (t === 'GroupItem') s += (it.clipped ? ' clipped' : '') + ' n=' + it.pageItems.length;
      if (it.opacity !== 100) s += ' op=' + Math.round(it.opacity);
      if (it.hidden) s += ' hidden';
    } catch (e) {}
    out.push(s);
  }
  function walk(list, d, path, sep) {
    var i, it, p;
    for (i = 0; i < list.length; i++) {
      it = list[i]; p = path + (path ? sep : '') + i;
      line(it, d, p);
      if (it.typename === 'GroupItem' && d < maxD) { var kids = [], k; for (k = 0; k < it.pageItems.length; k++) kids.push(it.pageItems[k]); walk(kids, d + 1, p, '.'); }
      else if (it.typename === 'PluginItem') envs.push({ it: it, d: d, p: p, at: out.length });
    }
  }
  walk(tops, 0, '', '.');
  // Огибающие раскрываем после обхода и с конца, чтобы пути остальных объектов не сдвинулись.
  var e, s, saved, j;
  for (j = envs.length - 1; j >= 0; j--) {
    e = envs[j];
    try {
      s = openSurface(doc, ab, e.it, null);
      saved = out; out = [];
      walk(s.items, e.d + 1, e.p + '/', '');
      var block = out; out = saved;
      closeSurface(s);
      Array.prototype.splice.apply(out, [e.at, 0].concat(block));
    } catch (err) { out = saved || out; out.splice(e.at, 0, '      ! не огибающая с мешем: ' + err.message); try { if (s) closeSurface(s); } catch (e2) {} }
  }
  writeText(argv[1], out.join('\n') + '\n');
  return ab.name + '#' + ab.n + ': ' + out.length + ' строк, огибающих ' + envs.length;
})(arguments);
