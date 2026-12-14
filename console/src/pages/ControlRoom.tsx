import { useControlRoom, useDemoStatus } from "../api/queries";
import { canDecide, useSession } from "../auth/session";
import { Blocks } from "../components/Blocks";
import { Crow } from "../components/control-room/Crow";
import { RouteMap } from "../components/control-room/RouteMap";
import { Simulator } from "../components/control-room/Simulator";
import { Volumes } from "../components/control-room/Volumes";
import { Pill, Problem, type Tone } from "../components/ui";
import { clock } from "../lib/format";
import { type Mood, tell } from "../lib/incident";

const TONES: Record<Mood, Tone> = { calm: "green", quiet: "yellow", silent: "red", over: "green" };

export function ControlRoom() {
  const { user } = useSession();
  const { data: room, error } = useControlRoom();
  const demo = useDemoStatus();
  const story = room && tell(room);
  return (
    <main className="control-room">
      <section className="card map-card">
        <header>
          <h1>Control room</h1>
          {story && <Pill tone={TONES[story.mood]}>{story.status}</Pill>}
          {room && <time dateTime={room.now}>{clock(room.now)}</time>}
        </header>
        <Problem error={error} />
        {room && <RouteMap room={room} />}
        {!room && !error && <Blocks height={380} />}
      </section>
      {room ? (
        <>
          <Crow room={room} />
          <Volumes room={room} />
        </>
      ) : (
        <>
          <aside className="card crow-panel loading">{!error && <Blocks height={380} />}</aside>
          <section className="card volumes">{!error && <Blocks height={90} />}</section>
        </>
      )}
      {canDecide(user) && demo.data?.is_enabled && <Simulator />}
    </main>
  );
}
