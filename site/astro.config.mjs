// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

// https://astro.build/config
export default defineConfig({
	site: 'https://beta.totallynotspying.ca',
	integrations: [
		starlight({
			title: 'Spotter',
			description: 'Crowd safety from the air. Beta documentation.',
			logo: {
				src: './src/assets/logo.jpg',
				alt: 'Spotter',
			},
			sidebar: [
				{ label: 'Promo', slug: 'overview/promo' },
				{ label: 'Tutorial', slug: 'tutorial' },
				{ label: 'Setup', slug: 'setup' },
				{ label: 'Workflow', slug: 'how-it-works/workflow' },
				{ label: 'Architecture', slug: 'architecture' },
				{
					label: 'Docs',
					items: [
						{ label: 'Getting started', slug: 'docs/getting-started' },
						{ label: 'Features', slug: 'docs/features' },
					],
				},
				{ label: 'Troubleshooting', slug: 'troubleshooting' },
				{ label: 'API', slug: 'api' },
				{ label: 'Contributing', slug: 'contributing' },
				{ label: 'Limitations', slug: 'limitations' },
			],
		}),
	],
});
