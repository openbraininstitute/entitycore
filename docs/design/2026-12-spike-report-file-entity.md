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
    node_populations: Mapped[list[NodePopulationSpikes]] = mapped_column(JSONB)
    t_start: Mapped[float]       # first spike, ms
    t_end: Mapped[float]         # last spike, ms
    number_spikes: Mapped[int] = mapped_column(BigInteger)  # total, all populations
```

Each item of `node_populations` holds a population's `name`, `number_spikes` and `number_spiking_nodes` (distinct node ids with at least one spike). One list keeps the names next to their counts, so they can't drift apart.

The metadata describes the whole file, so it is an upper bound for any part of it a simulation replays (e.g. a time window, or some of the populations). Clients use it to show and filter files, and to warn or refuse before downloading one, for example when the spikes can't fit in memory: every rank of a NEURODAMUS simulation reads all the replayed spikes. Sizing a simulation still comes from the spike file written for it (`replay_spikes` on the `Simulation`). So the metadata doesn't need to be exact, but it must not undercount. It is read from the file by whoever creates the entity, and entitycore doesn't check it against the file.

The create schema requires at least one population, with non-empty and distinct names, non-negative counts, no more spiking nodes than spikes in a population, a total equal to the sum of the populations, finite times and `t_start <= t_end`.

Users, and tasks acting for them, can update the metadata, e.g. to fill it in or correct it after the upload. The user update doesn't accept `circuit_id`, as the populations only make sense for that circuit; a different circuit means a new entity. After an update, the row is checked with the same rules as create, so an update that breaks them gets 422 and changes nothing.

As for the electrode arrays, a private spike report file can only refer to a circuit of its own project or to a public one.

Standard entity routes at `/spike-report-file`, with a filter on `circuit_id`.

### Assets

| Label | Kind | Content type | Purpose |
|---|---|---|---|
| `spike_report` | file | `application/x-hdf5` | SONATA spike file, with the spikes of one or more node populations |

The label is the one of the spike file of a `SimulationResult`, as the content is the same.

Consumers expect one `spike_report` asset per entity and fail with a clear error otherwise, as for the electrode arrays, whose clients select the weight matrix with exactly one match. entitycore doesn't limit the number: an entity can have no file anyway, since creating it and uploading the file are two requests, so consumers check for one file in any case.

Users can delete the asset and upload another file, then update the metadata. This includes an unfinished multipart upload, needed for files above the single-upload size limit: deleting the asset cancels it. Simulations aren't affected: each keeps its own copy of the spikes it replays.

## Alternatives considered

- **`GenericDataset`.** No circuit to filter on, not meant as workflow input, and a directory asset leaves the file to replay ambiguous.
- **A new asset label.** The file is a SONATA spike report like the one of a simulation result, so a second label for the same content adds nothing.
- **Allowing at most one `spike_report` asset per entity in entitycore.** It needs a new rule in the asset upload path shared by every entity, and covers only half of the requirement: consumers still have to handle an entity with no file.
- **Linking the entity to the simulations that replay it, and staging it when they run** (as for the electrode arrays). A stimulus can replay part of the file (a time window) at several times, so the file a simulation replays differs from the uploaded one. obi-one writes that file when it generates the simulation and stores it on the `Simulation` as `replay_spikes`, as for generated spikes. No link is needed.

## Consequences

- New table `spike_report_file` and a new `entitytype` value. No change to existing tables.
- The metadata is only as correct as what the client sends. Clients should compute it from the file, as the entitysdk helper does.

## Follow-ups

- entitysdk: `SpikeReportFile` model, and a helper that reads a spike file, creates the entity with its metadata and uploads the file. It computes the per-population counts (spikes and distinct spiking nodes) in one chunked pass over `spikes/<population>/node_ids`, so the cost stays one read of the file.
- obi-one: a stimulus block that replays the spikes of a `SpikeReportFile`.
