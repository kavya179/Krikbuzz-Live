"""
Serializers for matches, innings, and ball deliveries.
"""

from django.conf import settings
from django.db import transaction
from rest_framework import serializers

from matches.models import BallDelivery, Innings, Match
from ai_services.commentary import build_commentary_context, schedule_ball_commentary
from matches.realtime import (
    broadcast_ball_event,
    build_ball_event_payload,
    build_scoreboard_payload,
)
from predictions.services import process_delivery_predictions


class InningsSerializer(serializers.ModelSerializer):
    """Read serializer for innings scoreboard including computed overs and run rate."""

    overs = serializers.CharField(read_only=True)
    run_rate = serializers.FloatField(read_only=True)

    class Meta:
        model = Innings
        fields = (
            'id',
            'match',
            'innings_number',
            'batting_team',
            'bowling_team',
            'total_runs',
            'wickets',
            'legal_balls',
            'overs',
            'run_rate',
        )
        read_only_fields = fields


class InningsCreateSerializer(serializers.ModelSerializer):
    """Admin serializer for starting/creating an innings inside a match."""

    innings_number = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = Innings
        fields = ('innings_number', 'batting_team', 'bowling_team')

    def validate(self, attrs):
        match = self.context['match']
        batting_team = attrs['batting_team'].strip()
        bowling_team = attrs['bowling_team'].strip()

        if batting_team.lower() == bowling_team.lower():
            raise serializers.ValidationError(
                'batting_team and bowling_team must be different.'
            )

        valid_teams = {match.team_a.strip().lower(), match.team_b.strip().lower()}
        if batting_team.lower() not in valid_teams or bowling_team.lower() not in valid_teams:
            raise serializers.ValidationError(
                'batting_team and bowling_team must match the teams in this match.'
            )

        innings_number = attrs.get('innings_number')
        if innings_number is None:
            last_innings = match.innings.order_by('-innings_number').first()
            innings_number = (last_innings.innings_number + 1) if last_innings else 1
        elif match.innings.filter(innings_number=innings_number).exists():
            raise serializers.ValidationError(
                {'innings_number': 'An innings with this number already exists for this match.'}
            )

        attrs['batting_team'] = batting_team
        attrs['bowling_team'] = bowling_team
        attrs['innings_number'] = innings_number
        return attrs

    def create(self, validated_data):
        match = self.context['match']
        with transaction.atomic():
            locked_match = Match.objects.select_for_update().get(pk=match.pk)
            innings = Innings.objects.create(match=locked_match, **validated_data)
            locked_match.current_innings = innings
            if locked_match.status == Match.Status.UPCOMING:
                locked_match.status = Match.Status.LIVE
            locked_match.save(update_fields=['current_innings', 'status', 'updated_at'])
        return innings


class MatchListSerializer(serializers.ModelSerializer):
    """Serializer for listing matches with current and completed innings summaries."""

    current_innings = InningsSerializer(read_only=True)
    innings = InningsSerializer(many=True, read_only=True)
    result = serializers.ReadOnlyField()

    class Meta:
        model = Match
        fields = (
            'id',
            'team_a',
            'team_b',
            'status',
            'venue',
            'start_time',
            'result',
            'current_innings',
            'innings',
        )


class MatchDetailSerializer(serializers.ModelSerializer):
    """Serializer for match details including all innings scoreboards."""

    current_innings = InningsSerializer(read_only=True)
    innings = InningsSerializer(many=True, read_only=True)
    result = serializers.ReadOnlyField()

    class Meta:
        model = Match
        fields = (
            'id',
            'team_a',
            'team_b',
            'status',
            'venue',
            'start_time',
            'result',
            'current_innings',
            'innings',
            'lineups',
            'created_at',
            'updated_at',
        )


class MatchWriteSerializer(serializers.ModelSerializer):
    """Admin serializer for creating and updating matches."""

    class Meta:
        model = Match
        fields = (
            'id',
            'team_a',
            'team_b',
            'status',
            'venue',
            'start_time',
            'current_innings',
            'lineups',
        )
        read_only_fields = ('id',)

    def validate(self, attrs):
        team_a = attrs.get('team_a', getattr(self.instance, 'team_a', '')).strip()
        team_b = attrs.get('team_b', getattr(self.instance, 'team_b', '')).strip()
        if not team_a or not team_b:
            raise serializers.ValidationError('Both team_a and team_b are required.')
        if team_a.lower() == team_b.lower():
            raise serializers.ValidationError('team_a and team_b must be different teams.')

        current_innings = attrs.get('current_innings')
        if current_innings is not None:
            if self.instance is None or current_innings.match_id != self.instance.id:
                raise serializers.ValidationError(
                    {'current_innings': 'current_innings must belong to this match.'}
                )

        if 'team_a' in attrs:
            attrs['team_a'] = team_a
        if 'team_b' in attrs:
            attrs['team_b'] = team_b
        if 'venue' in attrs:
            attrs['venue'] = attrs['venue'].strip()
        return attrs


class BallDeliverySerializer(serializers.ModelSerializer):
    """Read serializer for ball deliveries."""

    is_legal_delivery = serializers.BooleanField(read_only=True)
    innings_number = serializers.IntegerField(source='innings.innings_number', read_only=True)

    class Meta:
        model = BallDelivery
        fields = (
            'id',
            'innings',
            'innings_number',
            'sequence_number',
            'match_sequence',
            'over_number',
            'ball_number',
            'runs',
            'extras',
            'extra_type',
            'is_legal_delivery',
            'is_wicket',
            'wicket_details',
            'batsman',
            'bowler',
            'commentary',
            'commentary_status',
            'timestamp',
        )
        read_only_fields = fields


class BallDeliveryCreateSerializer(serializers.Serializer):
    """Admin serializer that atomically records a delivery and updates innings totals."""

    innings_id = serializers.IntegerField(required=False)
    sequence_number = serializers.IntegerField(min_value=1, required=False)
    over_number = serializers.IntegerField(min_value=0, required=False)
    ball_number = serializers.IntegerField(min_value=1, max_value=6, required=False)
    runs = serializers.IntegerField(min_value=0, default=0)
    extras = serializers.IntegerField(min_value=0, required=False)
    extra_type = serializers.ChoiceField(
        choices=BallDelivery.ExtraType.choices,
        default=BallDelivery.ExtraType.NONE,
    )
    is_wicket = serializers.BooleanField(default=False)
    wicket_details = serializers.JSONField(required=False, allow_null=True)
    batsman = serializers.CharField(max_length=120, required=False, allow_blank=True, default='')
    bowler = serializers.CharField(max_length=120, required=False, allow_blank=True, default='')
    commentary = serializers.CharField(required=False, allow_blank=True, default='')

    def validate(self, attrs):
        extra_type = attrs.get('extra_type', BallDelivery.ExtraType.NONE)
        if 'extras' not in attrs:
            attrs['extras'] = 1 if extra_type in BallDelivery.ILLEGAL_EXTRA_TYPES else 0
        elif extra_type in BallDelivery.ILLEGAL_EXTRA_TYPES and attrs['extras'] < 1:
            raise serializers.ValidationError(
                {'extras': 'Wide and no-ball deliveries must award at least 1 extra run.'}
            )

        wicket_details = attrs.get('wicket_details')
        is_wicket = attrs.get('is_wicket', False)
        if wicket_details:
            is_wicket = True
        attrs['is_wicket'] = is_wicket
        return attrs

    def create(self, validated_data):
        match = self.context['match']
        innings_id = validated_data.pop('innings_id', None)

        with transaction.atomic():
            locked_match = Match.objects.select_for_update().get(pk=match.pk)
            if locked_match.status == Match.Status.COMPLETED:
                raise serializers.ValidationError(
                    'Cannot record deliveries for a completed match.'
                )

            if innings_id is not None:
                try:
                    innings = Innings.objects.select_for_update().get(
                        pk=innings_id,
                        match=locked_match,
                    )
                except Innings.DoesNotExist as exc:
                    raise serializers.ValidationError(
                        {'innings_id': 'Innings not found for this match.'}
                    ) from exc
            elif locked_match.current_innings_id is not None:
                innings = Innings.objects.select_for_update().get(
                    pk=locked_match.current_innings_id
                )
            else:
                raise serializers.ValidationError(
                    'Match has no active innings. Create an innings first or specify innings_id.'
                )

            if validated_data['is_wicket'] and innings.wickets >= 10:
                raise serializers.ValidationError(
                    'Cannot record another wicket; innings already has 10 wickets.'
                )

            last_delivery = innings.deliveries.order_by('-sequence_number').first()
            next_seq = (last_delivery.sequence_number + 1) if last_delivery else 1
            seq = validated_data.get('sequence_number')
            if seq is None:
                seq = next_seq
            elif last_delivery and seq <= last_delivery.sequence_number:
                raise serializers.ValidationError(
                    {
                        'sequence_number': (
                            f'sequence_number must be strictly greater than '
                            f'{last_delivery.sequence_number}.'
                        )
                    }
                )

            over_number = validated_data.get('over_number')
            ball_number = validated_data.get('ball_number')
            if over_number is None:
                over_number = innings.legal_balls // 6
            if ball_number is None:
                ball_number = (innings.legal_balls % 6) + 1

            last_match_seq = (
                BallDelivery.objects.filter(match=locked_match)
                .order_by('-match_sequence')
                .values_list('match_sequence', flat=True)
                .first()
            )
            match_seq = (last_match_seq + 1) if last_match_seq else 1

            extra_type = validated_data['extra_type']
            is_legal = extra_type not in BallDelivery.ILLEGAL_EXTRA_TYPES
            delivery_runs = validated_data['runs'] + validated_data['extras']

            innings.total_runs += delivery_runs
            if validated_data['is_wicket']:
                innings.wickets += 1
            if is_legal:
                innings.legal_balls += 1
            innings.save(
                update_fields=['total_runs', 'wickets', 'legal_balls', 'updated_at']
            )

            update_fields = []
            if locked_match.current_innings_id != innings.id:
                locked_match.current_innings = innings
                update_fields.append('current_innings')
            if locked_match.status == Match.Status.UPCOMING:
                locked_match.status = Match.Status.LIVE
                update_fields.append('status')
            if update_fields:
                update_fields.append('updated_at')
                locked_match.save(update_fields=update_fields)

            scoreboard_snapshot = build_scoreboard_payload(locked_match, innings)

            manual_commentary = validated_data.get('commentary', '')
            has_manual_commentary = bool(manual_commentary.strip())
            has_gemini_key = bool((getattr(settings, 'GEMINI_API_KEY', '') or '').strip())
            if has_manual_commentary:
                initial_commentary_status = BallDelivery.CommentaryStatus.READY
            elif has_gemini_key:
                initial_commentary_status = BallDelivery.CommentaryStatus.PENDING
            else:
                initial_commentary_status = BallDelivery.CommentaryStatus.NONE

            delivery = BallDelivery.objects.create(
                match=locked_match,
                innings=innings,
                sequence_number=seq,
                match_sequence=match_seq,
                over_number=over_number,
                ball_number=ball_number,
                runs=validated_data['runs'],
                extras=validated_data['extras'],
                extra_type=extra_type,
                is_wicket=validated_data['is_wicket'],
                wicket_details=validated_data.get('wicket_details'),
                batsman=validated_data.get('batsman', '').strip(),
                bowler=validated_data.get('bowler', '').strip(),
                commentary=manual_commentary,
                commentary_status=initial_commentary_status,
                scoreboard_snapshot=scoreboard_snapshot,
            )

            process_delivery_predictions(innings, delivery)

            event_payload = build_ball_event_payload(delivery, locked_match, innings)
            match_id = locked_match.id
            delivery_id = delivery.id
            commentary_context = (
                build_commentary_context(delivery, locked_match, innings, scoreboard_snapshot)
                if not delivery.commentary.strip()
                else None
            )

            def _after_commit():
                broadcast_ball_event(match_id, event_payload)
                if commentary_context is not None:
                    schedule_ball_commentary(delivery_id, commentary_context)

            transaction.on_commit(_after_commit)

        return delivery


class MatchSimulateSerializer(serializers.Serializer):
    """Validates parameters for admin match simulation."""

    overs_per_innings = serializers.IntegerField(min_value=1, max_value=20, default=2)
    seed = serializers.IntegerField(required=False, allow_null=True, default=None)
    delay_seconds = serializers.FloatField(min_value=0.0, max_value=2.0, default=0.0)
