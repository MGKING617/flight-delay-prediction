import { mount } from 'svelte';

import '@fontsource-variable/noto-sans-kr/wght.css';
import '@fontsource/jua/400.css';
import App from './App.svelte';
import './styles.css';

const target = document.getElementById('root');
if (!target) throw new Error('root element missing');

mount(App, { target });
