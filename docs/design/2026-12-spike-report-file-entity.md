# SpikeReportFile entity

- Status: Draft
- Date: 2026-12-07
- Author: @ilkilic
- Issues:
- Pull requests:

## Context

Users want to replay their own spikes in a circuit simulation, instead of spikes that obi-one generates (Poisson, synchronous, ...). The spikes come as a SONATA spike file, the same format the generated spike files and the simulation outputs use. The file must be uploaded once, linked to the circuit it was made for, and selected as the input of a stimulus block.

No entity fits today. `GenericDataset` has no circuit, isn't meant as workflow input, and holds a directory. `SimulationResult` needs a simulation that ran. Spike files on a `Simulation` (label `replay_spikes`) are a copy made for that simulation, not an input users can pick.

## Decision

### Entity

`SpikeReportFile`, an `Entity` with a name, a description and full-text search, shaped like `SimulatableExtracellularRecordingArray`:

```python
class SpikeReportFile(Entity, NameDescriptionVectorMixin):
    __tablename__ = EntityType.spike_report_file.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    circuit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("circuit.id"), index=True)
    node_population_names: Mapped[STRING_LIST]
    t_start: Mapped[float]       # first spike, ms
    t_end: Mapped[float]         # last spike, ms
    number_spikes: Mapped[int] = mapped_column(BigInteger)
```

The metadata is read from the file by whoever creates the entity, so a client can show, filter and check a file without downloading it. It is not checked against the file: a stimulus that replays the spikes reads the file itself. The create schema requires at least one population, with non-empty and distinct names, a non-negative spike count, finite times and `t_start <= t_end`.

The circuit and the metadata describe the file, so the user update doesn't accept them: a different file or circuit means a new entity. The admin update keeps them, to fix data.

As for the electrode arrays, a private spike report file can only refer to a circuit of its own project or to a public one.

Standard entity routes at `/spike-report-file`, with a filter on `circuit_id`.

### Assets

| Label | Kind | Content type | Purpose |
|---|---|---|---|
| `spike_report` | file | `application/x-hdf5` | SONATA spike file, with the spikes of one or more node populations |

The label is the one of the spike file of a `SimulationResult`, as the content is the same.

## Alternatives considered

- **`GenericDataset`.** No circuit to filter on, not meant as workflow input, and a directory asset leaves the file to replay ambiguous.
- **A new asset label.** The file is a SONATA spike report like the one of a simulation result, so a second label for the same content adds nothing.
- **Linking the entity to the simulations that replay it, and staging it when they run** (as for the electrode arrays). A stimulus can replay part of the file (a time window) at several times, so the file a simulation replays differs from the uploaded one. obi-one writes that file when it generates the simulation and stores it on the `Simulation` as `replay_spikes`, as for generated spikes. No link is needed.

## Consequences

- New table `spike_report_file` and a new `entitytype` value. No change to existing tables.
- The file and its metadata are only consistent if the asset isn't replaced. Assets are immutable, but a user who may delete the asset can upload a different file under the same entity.

## Follow-ups

- entitysdk: `SpikeReportFile` model, and a helper that reads a spike file, creates the entity with its metadata and uploads the file.
- obi-one: a stimulus block that replays the spikes of a `SpikeReportFile`.

## Open questions

- Should an entity accept only one `spike_report` asset, and should that asset be protected from deletion once uploaded? Neither is enforced for any label today.
