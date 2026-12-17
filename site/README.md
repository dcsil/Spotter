# Spotter beta site

Public docs for the Spotter beta, for [beta.totallynotspying.ca](https://beta.totallynotspying.ca).

The pages are an [Astro Starlight](https://starlight.astro.build/) site in `src/content/docs/`. The sidebar is set in `astro.config.mjs`. Pages that are still stubs say so on the page.

## Preview

```sh
cd site
npm ci
npm run dev
```

The dev server prints a localhost URL. `npm run build && npm run preview` serves the production build.
