<script lang="ts">
  import { t, type Locale } from '../i18n';
  import { localizedAirportDetails, localizedCity, searchAirports, type AirportOption } from './airportSearch';

  interface Props {
    id: string;
    label: string;
    airports: AirportOption[];
    locale: Locale;
    value?: string;
    exclude?: string;
    disabled?: boolean;
    onSelectionChange?: () => void;
  }

  let {
    id, label, airports, locale, value = $bindable(''), exclude = '', disabled = false,
    onSelectionChange = () => {},
  }: Props = $props();

  let query = $state('');
  let open = $state(false);
  let activeIndex = $state(0);

  const selected = $derived(airports.find((airport) => airport.code === value));
  const suggestions = $derived.by(() => {
    const search = value ? '' : query.trim().toLocaleLowerCase();
    return searchAirports(airports, search, exclude);
  });

  function description(airport: AirportOption): string {
    return `${airport.code} · ${localizedCity(airport, locale)}`;
  }

  $effect(() => {
    if (!open) query = selected ? description(selected) : '';
  });

  function edit(event: Event) {
    query = (event.currentTarget as HTMLInputElement).value;
    open = true;
    activeIndex = 0;
    if (value) {
      value = '';
      onSelectionChange();
    }
  }

  function choose(airport: AirportOption) {
    value = airport.code;
    query = description(airport);
    open = false;
    onSelectionChange();
  }

  function keydown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) {
        query = '';
        open = true;
        activeIndex = 0;
      } else if (suggestions.length) {
        activeIndex = (activeIndex + (event.key === 'ArrowDown' ? 1 : -1) + suggestions.length)
          % suggestions.length;
      }
    } else if (event.key === 'Enter' && open) {
      event.preventDefault();
      const airport = suggestions[activeIndex];
      if (airport) choose(airport);
    } else if (event.key === 'Escape' && open) {
      event.preventDefault();
      open = false;
    }
  }
</script>

<div class="airport-search">
  <label for={id}>{label}</label>
  <input
    {id}
    {disabled}
    type="search"
    role="combobox"
    autocomplete="off"
    placeholder={t(locale, 'airportSearch')}
    aria-autocomplete="list"
    aria-controls={`${id}-options`}
    aria-expanded={open}
    aria-activedescendant={open && suggestions[activeIndex] ? `${id}-${suggestions[activeIndex]?.code}` : undefined}
    value={query}
    onfocus={(event) => { open = true; query = selected ? description(selected) : ''; activeIndex = 0; event.currentTarget.select(); }}
    oninput={edit}
    onkeydown={keydown}
    onblur={() => { open = false; }}
  />
  {#if open}
    <div class="airport-options" id={`${id}-options`} role="listbox" aria-label={label}>
      {#each suggestions as airport, index (airport.code)}
        <button
          id={`${id}-${airport.code}`}
          type="button"
          role="option"
          aria-selected={index === activeIndex}
          class:active={index === activeIndex}
          onpointerdown={(event) => event.preventDefault()}
          onclick={() => choose(airport)}
        >
          <strong>{description(airport)}</strong>
          <span>{localizedAirportDetails(airport, locale)}</span>
        </button>
      {:else}
        <p>{t(locale, 'noAirportsFound')}</p>
      {/each}
    </div>
  {/if}
</div>
