import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
export default [
  { ignores: ['dist'] },
  {
    files: ['**/*.{js,jsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      parserOptions: { ecmaFeatures: { jsx: true } },
      globals: { ...globals.browser, ...globals.node },
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
      jsx: {
        rules: {
          'mark-components': {
            create(context) {
              return {
                JSXOpeningElement({ name }) {
                  while (name.type === 'JSXMemberExpression') name = name.object
                  if (name.type === 'JSXIdentifier' && /^[A-Z]/.test(name.name)) {
                    context.sourceCode.markVariableAsUsed(name.name, name)
                  }
                },
              }
            },
          },
        },
      },
    },
    rules: {
      ...js.configs.recommended.rules,
      'jsx/mark-components': 'error',
      ...reactHooks.configs.recommended.rules,
      'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],
    },
  },
]
