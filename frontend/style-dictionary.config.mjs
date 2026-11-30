/**
 * Style Dictionary Configuration (ESM)
 * Transforms design tokens into platform-specific formats
 * 
 * Run with: npm run build-tokens
 */

import StyleDictionary from 'style-dictionary';

export default {
  source: ['src/design-tokens/tokens.json'],
  platforms: {
    css: {
      transformGroup: 'web',
      buildPath: 'src/styles/tokens/',
      files: [
        {
          destination: 'variables.css',
          format: 'css/variables',
          options: {
            selector: ':root',
          },
        },
        {
          destination: 'variables.dark.css',
          format: 'css/variables',
          options: {
            selector: '[data-theme="dark"]',
          },
        },
      ],
    },
    json: {
      transformGroup: 'web',
      buildPath: 'src/styles/tokens/',
      files: [
        {
          destination: 'tokens.json',
          format: 'json',
        },
      ],
    },
  },
};