import { readFile } from 'node:fs/promises';

export async function loadWidgetStyles() {
  const [brand, widget] = await Promise.all([
    readFile(new URL('../src/brand.css', import.meta.url), 'utf8'),
    readFile(new URL('./widget.css', import.meta.url), 'utf8'),
  ]);
  const urls = await Promise.all([...brand.matchAll(/url\('\/fonts\/([\w-]+\.woff2)'\)/g)].map(async ([url, file]) => {
    const bytes = await readFile(new URL('../public/fonts/' + file, import.meta.url));
    return [url, `url('data:font/woff2;base64,${bytes.toString('base64')}')`];
  }));
  return urls.reduce((css, [url, inline]) => css.replace(url, inline), brand) + widget;
}
