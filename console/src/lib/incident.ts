/** What the crow says about the routes, from the control room's data. */

import type { ControlRoom, IncidentStatus, Notice, RouteStatus } from "../api/types";
import { duration, words } from "./format";

// So many late payments on one route are worth a word, before Crow is sure of a problem.
const WORTH_A_LOOK = 3;
const LATE_AFTER_USUAL = 2.5;
const LATE_AT_LEAST_S = 5;

const PAST_SHOWN = 3;

export type Mood = "calm" | "quiet" | "silent" | "over";

export interface Step {
  key: string;
  state: "done" | "waiting" | "fact";
  text: string;
  at: string | null;
}

export interface Story {
  mood: Mood;
  /** The bank to look at. */
  bank: string | null;
  status: string;
  title: string;
  text: string;
  numbers: { value: string; name: string }[];
  steps: Step[];
  /** The message that waits for a person. */
  notice: Notice | null;
}

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);
const mean = (values: number[]) => sum(values) / values.length;
const count = (value: number, one: string) => `${value} ${one}${value === 1 ? "" : "s"}`;
const between = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / 1000;

const list = (names: string[]) =>
  names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;

/** Large amounts in short, e.g. PKR 1.1M. */
export function shortMoney(rupees: number): string {
  if (rupees >= 999_500) return `PKR ${(rupees / 1e6).toFixed(1)}M`;
  return rupees >= 1000 ? `PKR ${Math.round(rupees / 1000)}K` : `PKR ${rupees}`;
}

/** e.g. 24 seconds or 3 minutes. */
export function spell(seconds: number): string {
  if (seconds < 90) return count(Math.max(Math.round(seconds), 1), "second");
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? count(minutes, "minute") : duration(seconds);
}

/** What an incident is about, e.g. HBL on 1LINK. */
export function nameOf({ banks, rails, is_whole_bank, is_whole_rail }: IncidentStatus): string {
  const rail = list(rails.map(words));
  if (is_whole_rail) return rail;
  return is_whole_bank ? list(banks.map(words)) : `${list(banks.map(words))} on ${rail}`;
}

/** How long a usual answer takes over these routes, e.g. 2.1, or null if nobody knows yet. */
export function usualAnswer(routes: (RouteStatus | undefined)[]): string | null {
  const known = routes.flatMap((route) => route?.usual_seconds ?? []);
  return known.length > 0 ? mean(known).toFixed(1) : null;
}

/** The same with its verb, e.g. HBL and UBL on 1LINK are. */
const itIs = (incident: IncidentStatus) =>
  `${nameOf(incident)} ${incident.is_whole_rail || incident.banks.length === 1 ? "is" : "are"}`;

export function tell(room: ControlRoom): Story {
  const { incident } = room;
  if (incident && !incident.recovered_at) return tellOfIncident(room, incident);
  const quiet = findQuietRoute(room);
  if (quiet) return tellOfQuiet(room, quiet);
  return incident ? tellOfRecovery(incident) : tellOfCalm(room);
}

const waitingOn = (room: ControlRoom, route: RouteStatus) =>
  room.moving.filter(
    ({ rail, bank, answered_at }) => rail === route.rail && bank === route.bank && !answered_at,
  );

function findQuietRoute(room: ControlRoom): RouteStatus | undefined {
  return room.routes.find((route) => {
    const late = Math.max((route.usual_seconds ?? 0) * LATE_AFTER_USUAL, LATE_AT_LEAST_S);
    const isLate = waitingOn(room, route).filter(
      ({ sent_at }) => between(sent_at, room.now) > late,
    );
    return isLate.length >= WORTH_A_LOOK;
  });
}

function tellOfCalm(room: ControlRoom): Story {
  const answered = sum(room.volumes.map((one) => one.answered + one.late));
  const all = answered + sum(room.volumes.map((one) => one.waiting));
  const usual = usualAnswer(room.routes);
  const isBusy = room.per_minute > 0;
  return {
    mood: "calm",
    bank: null,
    status: isBusy ? "All banks are answering" : "No payments right now",
    title: isBusy ? "I am watching every payment." : "Nothing is on its way.",
    text: isBusy
      ? "I know how fast each bank usually answers. If one goes quiet, I will tell you."
      : "As soon as payments move, they show here.",
    numbers: [
      { value: String(room.per_minute), name: "a minute" },
      { value: usual ? `${usual} s` : "–", name: "usual answer" },
      { value: all ? `${Math.floor((answered / all) * 100)}%` : "–", name: "answered" },
    ],
    steps: room.past.slice(0, PAST_SHOWN).map((incident) => ({
      key: incident.id,
      state: "fact",
      text: `${nameOf(incident)}. Quiet for ${spell(quietFor(incident))}, ${count(incident.payments, "payment")}.`,
      at: incident.noticed_at,
    })),
    notice: null,
  };
}

function tellOfQuiet(room: ControlRoom, route: RouteStatus): Story {
  const bank = words(route.bank);
  const waiting = waitingOn(room, route);
  const usual = usualAnswer([route]);
  return {
    mood: "quiet",
    bank: route.bank,
    status: `${bank} is slow`,
    title: `${bank} has gone quiet.`,
    text: usual
      ? `It usually answers in ${usual} seconds. These payments have waited much longer.`
      : "These payments have waited for a while.",
    numbers: [
      { value: String(waiting.length), name: "waiting" },
      { value: shortMoney(sum(waiting.map(({ amount }) => Number(amount)))), name: "on the way" },
      {
        value: `${Math.round(between(waiting[0]?.sent_at ?? room.now, room.now))} s`,
        name: "the oldest",
      },
    ],
    steps: [
      {
        key: "seen",
        state: "done",
        text: `Saw that answers on ${words(route.rail)} are missing`,
        at: null,
      },
      {
        key: "check",
        state: "waiting",
        text: "Making sure that it is not just a few payments",
        at: null,
      },
    ],
    notice: null,
  };
}

function tellOfIncident(room: ControlRoom, incident: IncidentStatus): Story {
  const isBack =
    incident.answering_since !== null && !room.routes.some(({ is_silent }) => is_silent);
  const delay = incident.notices.find(({ kind }) => kind === "delay");
  return {
    mood: "silent",
    bank: incident.banks[0] ?? null,
    status: "1 incident",
    title: isBack ? `${itIs(incident)} answering again.` : titleOf(incident),
    text: isBack
      ? "The waiting payments are getting their answers now."
      : whatStillWorks(room, incident),
    numbers: [
      { value: String(incident.waiting), name: "waiting" },
      { value: shortMoney(incident.waiting_amount), name: "not arrived" },
      {
        value: String(incident.complaints),
        name: incident.complaints === 1 ? "complaint" : "complaints",
      },
    ],
    steps: [
      {
        key: "noticed",
        state: "done",
        text: `Noticed after ${spell(between(incident.started_at, incident.noticed_at))}`,
        at: incident.noticed_at,
      },
      {
        key: "grouped",
        state: "done",
        text: `Grouped ${count(incident.payments, "payment")} into one incident`,
        at: null,
      },
      ...(delay ? [stepOf(delay, "that it is delayed")] : []),
      complaintStep(incident, "No customer has complained yet"),
    ],
    notice: delay?.approved_at === null ? delay : null,
  };
}

function titleOf(incident: IncidentStatus): string {
  const rail = list(incident.rails.map(words));
  if (incident.is_whole_rail) return `No bank answers on ${rail}.`;
  const banks = list(incident.banks.map(words));
  if (incident.is_whole_bank) return `${banks} does not answer at all.`;
  return `${banks} ${incident.banks.length === 1 ? "does" : "do"} not answer on ${rail}.`;
}

const doesAnswer = (route: RouteStatus) => !route.is_silent && route.last_answers.at(-1) === true;

/** Narrows the fault down, and says only what the latest answers show. */
function whatStillWorks(room: ControlRoom, { banks, rails, ...incident }: IncidentStatus): string {
  const allAnswer = (routes: RouteStatus[]) => routes.length > 0 && routes.every(doesAnswer);
  const otherRails = room.routes.filter(({ rail }) => !rails.includes(rail));
  if (incident.is_whole_rail) {
    return allAnswer(otherRails)
      ? `The same banks answer on ${words(otherRails[0]?.rail ?? "")}, so the fault is in ${list(rails.map(words))}.`
      : "The payments leave, but no bank confirms them.";
  }
  const doOthersAnswer = allAnswer(room.routes.filter(({ bank }) => !banks.includes(bank)));
  const sameBanks = otherRails.filter(({ bank }) => banks.includes(bank));
  if (allAnswer(sameBanks)) {
    const way = `${words(sameBanks[0]?.rail ?? "")} to ${list(banks.map(words))}`;
    const others = doOthersAnswer ? ", and so do the other banks" : "";
    return `${way} still works${others}. Only this route is down.`;
  }
  return doOthersAnswer
    ? "Every other bank is answering, so the fault is not on our side."
    : "The payments leave, but nobody confirms them.";
}

function stepOf(notice: Notice, about: string): Step {
  if (notice.approved_at === null) {
    return {
      key: notice.kind,
      state: "waiting",
      text: "Wrote a message. It needs your approval",
      at: null,
    };
  }
  const told =
    notice.recipients > 0
      ? `${count(notice.recipients, "customer")} told ${about}`
      : "it is going out now";
  return {
    key: notice.kind,
    state: "done",
    text: `${notice.approved_by ?? "Someone"} approved, ${told}`,
    at: notice.approved_at,
  };
}

function complaintStep(incident: IncidentStatus, none: string): Step {
  const { first_complaint_at: first, noticed_at: noticed } = incident;
  let text = none;
  if (first) {
    const after = between(noticed, first);
    text =
      after > 0
        ? `The first complaint came ${spell(after)} after Crow noticed`
        : "A customer complained before Crow noticed";
  }
  return { key: "complaint", state: "fact", text, at: first };
}

const quietFor = (incident: IncidentStatus) =>
  between(
    incident.started_at,
    incident.answering_since ?? incident.recovered_at ?? incident.noticed_at,
  );

function tellOfRecovery(incident: IncidentStatus): Story {
  const delay = incident.notices.find(({ kind }) => kind === "delay");
  const arrival = incident.notices.find(({ kind }) => kind === "arrival");
  const missing = incident.waiting + incident.not_arrived;
  return {
    mood: "over",
    bank: null,
    status: "All banks are answering",
    title: `${itIs(incident)} back. ${
      missing === 0 ? "No payment was lost." : `${count(missing, "payment")} did not arrive.`
    }`,
    text: `It was quiet for ${spell(quietFor(incident))}. ${
      missing === 0
        ? "Every waiting payment now has its answer."
        : "Those need to be looked at one by one."
    }`,
    numbers: [
      { value: String(incident.arrived), name: "arrived" },
      { value: shortMoney(incident.amount), name: "checked" },
      { value: String(missing), name: "missing" },
    ],
    steps: [
      {
        key: "matched",
        state: "done",
        text: "Matched every payment with the bank’s answer",
        at: incident.recovered_at,
      },
      delay?.approved_at
        ? stepOf(delay, "that it was delayed")
        : {
            key: "delay",
            state: "fact",
            text: "Nobody approved the message, so none was sent",
            at: null,
          },
      ...(arrival ? [stepOf(arrival, "that it arrived")] : []),
      complaintStep(incident, "No customer complained"),
    ],
    notice: arrival?.approved_at === null ? arrival : null,
  };
}
