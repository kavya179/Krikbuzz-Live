# Generated cleanly for Phase 4 global match_sequence & scoreboard_snapshot

import django.db.models.deletion
from django.db import migrations, models


def backfill_balldelivery_match_and_sequence(apps, schema_editor):
    BallDelivery = apps.get_model('matches', 'BallDelivery')
    per_match_counters = {}
    deliveries = (
        BallDelivery.objects.select_related('innings')
        .order_by('innings__match_id', 'innings__innings_number', 'sequence_number', 'id')
    )
    for delivery in deliveries:
        match_id = delivery.innings.match_id
        next_seq = per_match_counters.get(match_id, 0) + 1
        per_match_counters[match_id] = next_seq
        delivery.match_id = match_id
        delivery.match_sequence = next_seq
        delivery.save(update_fields=['match', 'match_sequence'])


class Migration(migrations.Migration):

    dependencies = [
        ('matches', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='balldelivery',
            name='match',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='deliveries',
                to='matches.match',
            ),
        ),
        migrations.AddField(
            model_name='balldelivery',
            name='match_sequence',
            field=models.PositiveIntegerField(null=True),
        ),
        migrations.AddField(
            model_name='balldelivery',
            name='scoreboard_snapshot',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.RunPython(
            backfill_balldelivery_match_and_sequence,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name='balldelivery',
            name='match',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='deliveries',
                to='matches.match',
            ),
        ),
        migrations.AlterField(
            model_name='balldelivery',
            name='match_sequence',
            field=models.PositiveIntegerField(),
        ),
        migrations.AddConstraint(
            model_name='balldelivery',
            constraint=models.UniqueConstraint(
                fields=('match', 'match_sequence'),
                name='unique_match_sequence_per_match',
            ),
        ),
    ]
