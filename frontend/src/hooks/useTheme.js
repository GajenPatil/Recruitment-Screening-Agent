import { useEffect, useState } from 'react';
const initial = () => localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
export function useTheme() {
    const [theme, setTheme] = useState(initial);
    useEffect(() => { document.documentElement.classList.toggle('dark', theme === 'dark'); localStorage.setItem('theme', theme); }, [theme]);
    return { theme, toggle: () => setTheme(value => value === 'dark' ? 'light' : 'dark') };
}
