import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

const repo = 'stopframe';
const site = 'https://dass-blood.github.io';
const base = '/' + repo + '/';
const group = (label, slugs) => ({ label, items: slugs.map((slug) => ({ slug })) });

export default defineConfig({
  site,
  base,
  trailingSlash: 'always',
  publicDir: '../assets',
  integrations: [
    starlight({
      title: repo,
      favicon: '/icon.png',
      description: 'Inspect traps, stack frames and local values in Blood programs with GDB.',
      head: [
        { tag: 'meta', attrs: { property: 'og:image', content: site + base + 'social-preview.png' } },
        { tag: 'meta', attrs: { name: 'twitter:image', content: site + base + 'banner.png' } },
      ],
      social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/dass-blood/' + repo }],
      customCss: ['./src/theme.css'],
      components: {
        Header: './src/components/Header.astro',
        ThemeProvider: './src/components/ThemeProvider.astro',
        MobileMenuFooter: './src/components/MobileLinks.astro',
        Hero: './src/components/Hero.astro',
        Footer: './src/components/Footer.astro',
      },
      sidebar: [
        group('Get started', ['overview', 'installation', 'quickstart']),
        group('Concepts', ['concepts/decoding', 'concepts/guard']),
        group('Guides', ['guides/gdb', 'guides/scripting', 'guides/mcp', 'guides/troubleshooting']),
        group('Reference', ['reference/cli', 'reference/json', 'reference/types', 'reference/mcp']),
        group('Compatibility', ['compatibility/platforms', 'compatibility/versions', 'compatibility/limits']),
        group('Development', [
          'development/architecture',
          'development/fingerprints',
          'development/tests',
          'development/contributing',
          'development/security',
        ]),
      ],
    }),
  ],
});
