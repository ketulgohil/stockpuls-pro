/**
 * Style Dictionary Configuration
 * Transforms design tokens into platform-specific formats
 * 
 * Run with: npx style-dictionary build --config style-dictionary.config.js
 */

const StyleDictionary = require('style-dictionary');

StyleDictionary.registerTransform({
  name: 'color/hex',
  type: 'value',
  matcher: (token) => token.type === 'color',
  transformer: (token) => token.value,
});

StyleDictionary.registerTransform({
  name: 'size/px',
  type: 'value',
  matcher: (token) => token.type === 'dimension' || (token.value && typeof token.value === 'string' && token.value.endsWith('px')),
  transformer: (token) => token.value,
});

StyleDictionary.registerTransform({
  name: 'time/ms',
  type: 'value',
  matcher: (token) => token.type === 'duration' || (token.value && typeof token.value === 'string' && token.value.endsWith('ms')),
  transformer: (token) => token.value,
});

StyleDictionary.registerTransform({
  name: 'fontFamily',
  type: 'value',
  matcher: (token) => token.type === 'fontFamily',
  transformer: (token) => token.value,
});

StyleDictionary.registerTransformGroup({
  name: 'custom/web',
  transforms: [
    'attribute/cti',
    'name/cti/kebab',
    'color/hex',
    'size/px',
    'time/ms',
    'fontFamily',
  ],
});

module.exports = {
  source: ['src/design-tokens/tokens.json'],
  platforms: {
    css: {
      transformGroup: 'custom/web',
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
    js: {
      transformGroup: 'custom/web',
      buildPath: 'src/styles/tokens/',
      files: [
        {
          destination: 'tokens.js',
          format: 'javascript/es6',
        },
        {
          destination: 'tokens.ts',
          format: 'typescript/es6-declarations',
        },
      ],
    },
    json: {
      transformGroup: 'custom/web',
      buildPath: 'src/styles/tokens/',
      files: [
        {
          destination: 'tokens.json',
          format: 'json',
        },
      ],
    },
    // For React Native / Expo
    reactNative: {
      transformGroup: 'custom/web',
      buildPath: 'src/styles/tokens/',
      files: [
        {
          destination: 'tokens.rn.js',
          format: 'react-native',
        },
      ],
    },
    // For Tailwind CSS integration
    tailwind: {
      transformGroup: 'custom/web',
      buildPath: 'src/styles/tokens/',
      files: [
        {
          destination: 'tailwind.config.js',
          format: (dictionary) => {
            const tokens = dictionary.allTokens;
            const config = {
              theme: {
                extend: {
                  colors: {},
                  spacing: {},
                  borderRadius: {},
                  boxShadow: {},
                  transitionDuration: {},
                  transitionTimingFunction: {},
                  zIndex: {},
                  fontFamily: {},
                },
              },
            };

            tokens.forEach((token) => {
              const path = token.path;
              const value = token.value;

              if (path[0] === 'color') {
                const colorPath = path.slice(1).join('-');
                config.theme.extend.colors[colorPath] = value;
              } else if (path[0] === 'spacing') {
                config.theme.extend.spacing[path[1]] = value;
              } else if (path[0] === 'borderRadius') {
                config.theme.extend.borderRadius[path[1]] = value;
              } else if (path[0] === 'shadow') {
                config.theme.extend.boxShadow[path[1]] = value;
              } else if (path[0] === 'transition') {
                if (path[1] === 'duration') {
                  config.theme.extend.transitionDuration[path[2]] = value;
                } else if (path[1] === 'easing') {
                  config.theme.extend.transitionTimingFunction[path[2]] = value;
                }
              } else if (path[0] === 'zIndex') {
                config.theme.extend.zIndex[path[1]] = value;
              } else if (path[0] === 'font') {
                config.theme.extend.fontFamily[path[1]] = value;
              }
            });

            return `module.exports = ${JSON.stringify(config, null, 2)};`;
          },
        },
      ],
    },
  },
};